"""Install a private trial on a dedicated, existing k3s node."""

import json
import subprocess
import tempfile
import time
from pathlib import Path

import click

from cli import wizard_output as ui
from cli.remote_factory import images, resources
from cli.remote_factory.transport import run

K = f"k3s kubectl -n {resources.NS}"
PREFLIGHT = """set -eu
command -v python3 >/dev/null
k3s secrets-encrypt status --output json | python3 -c 'import json,sys;sys.exit(json.load(sys.stdin)["enable"] is not True)'
k3s kubectl get storageclass local-path >/dev/null
k3s kubectl get nodes -o json | python3 -c 'import json,sys; node,=json.load(sys.stdin)["items"];sys.exit(node["status"]["nodeInfo"]["architecture"]!="amd64" or not any(c["type"]=="Ready" and c["status"]=="True" for c in node["status"]["conditions"]))'
k3s kubectl get ns -o json
"""
DATABASE = """set -eu
if [ -z "$(k3s kubectl -n factory-hub get secret db-access --ignore-not-found -o name)" ]; then
 password=$(openssl rand -hex 32)
 printf 'POSTGRES_PASSWORD=%s\\nDATABASE_URL=postgres://postgres:%s@db:5432/windmill\\n' "$password" "$password" | k3s kubectl -n factory-hub create secret generic db-access --from-env-file=/dev/stdin
fi
"""
LABEL = "startup.dev/hub"
PHASE = "startup.dev/phase"


def isolated_runners(meta):
    labels = meta.get("labels", {})
    return (
        meta["name"] == "factory-runners"
        and labels.get("startup.dev/runner-pilot") == "true"
        and labels.get("pod-security.kubernetes.io/enforce") == "restricted"
    )


def inspect_vm(ssh, *, allow_runners=False):
    try:
        namespaces = json.loads(run(ssh, PREFLIGHT))["items"]
    except (ValueError, KeyError, click.ClickException):
        raise click.ClickException(
            "Check private SSH, one ready amd64 k3s node, local-path storage and Secret encryption."
        ) from None
    phase = "empty"
    for item in namespaces:
        meta = item["metadata"]
        if meta["name"] in ("default", "kube-system", "kube-public", "kube-node-lease"):
            continue
        if allow_runners and isolated_runners(meta):
            continue
        labels = meta.get("labels", {})
        phase = labels.get(PHASE)
        if (
            meta["name"] != resources.NS
            or labels.get(LABEL) != images.REVISION
            or phase not in ("installing", "ready")
        ):
            raise click.ClickException(
                "Use a dedicated VM. Refusing to change an existing namespace or another Hub version."
            )
    return phase


def apply(ssh, items):
    data = {"kind": "List", "apiVersion": "v1", "items": list(items)}
    run(ssh, f"{K} apply -f -", payload=json.dumps(data).encode())


def wait(ssh, *names):
    for name in names:
        ui.info(f"Waiting for {name}")
        run(ssh, f"{K} rollout status deployment/{name} --timeout=240s")


def verify(ssh):
    wait(ssh, "db", "windmill", "control", "worker", "ui")
    # Ready pods can precede service discovery and worker registration.
    for attempt in range(4):
        try:
            check_board(ssh)
            return
        except click.ClickException as exc:
            if attempt == 3:
                raise click.ClickException(
                    f"Hub readiness check failed. {exc.format_message()}"
                ) from None
            time.sleep(3)


def check_board(ssh):
    run(ssh, f"{K} exec -i deploy/windmill -- python -", payload=CHECK.encode())
    if (
        run(
            ssh,
            f"{K} exec -i deploy/db -- psql -U postgres -d windmill -XAtq -v ON_ERROR_STOP=1",
            payload=WORKERS.encode(),
        ).strip()
        != b"t"
    ):
        raise click.ClickException(
            "Expected separate live factory-control and factory-work consumers."
        )


def install(ssh, phase):
    if phase == "ready":
        verify(ssh)
        ui.success("Existing Hub verified. No changes made.")
        return
    ui.info("Building the pinned Hub and Windmill OSS images locally")
    with tempfile.TemporaryDirectory(prefix="factory-build-") as tmp:
        try:
            archive = images.build(Path(tmp))
        except (OSError, subprocess.SubprocessError):
            raise click.ClickException(
                "Local build failed. Check gh repository access, Docker Buildx and disk space."
            ) from None
        if phase == "empty":
            namespace = {
                "kind": "Namespace",
                "apiVersion": "v1",
                "metadata": {
                    "name": resources.NS,
                    "labels": {LABEL: images.REVISION, PHASE: "installing"},
                },
            }
            run(ssh, "k3s kubectl create -f -", payload=json.dumps(namespace).encode())
        ui.info("Sending images over private SSH")
        run(ssh, "k3s ctr images import -", archive=archive)
        ui.info("Preparing database credentials and the native Factory workflow")
        run(ssh, DATABASE)
        apply(ssh, resources.backend())
        wait(ssh, "db", "windmill")
        initialize(ssh, Path(tmp) / "hub")
    apply(ssh, resources.frontend())
    if phase == "installing":
        # A previous image may be in CrashLoopBackOff under the same tag.
        run(ssh, f"{K} rollout restart deployment/ui")
    verify(ssh)
    run(ssh, f"k3s kubectl label ns {resources.NS} {PHASE}=ready --overwrite")
    ui.success("Private Hub installed and verified.")


# Use the pinned Hub's conditional seed update. Only this small adapter and
# the seed routine run on the node. Passwords never cross the SSH connection.
ADAPTER = """
from pathlib import Path
import tempfile
import time
with tempfile.TemporaryDirectory() as tmp:
    adapter = Path(tmp)/"exec"
    adapter.write_text('''#!/bin/sh
set -eu
test "$1" = exec
test "$2" = -T
case "$3" in
  db) target=db ;;
  worker) target=windmill ;;
  *) exit 1 ;;
esac
shift 3
exec k3s kubectl -n factory-hub exec -i deploy/$target -- "$@"
''')
    adapter.chmod(0o700)
    path=Path('/root/.startup-factory-remote')
    path.mkdir(mode=0o700,exist_ok=True)
    password=path/'admin'
    bootstrap([str(adapter)],password)
    subprocess.run(['k3s','kubectl','-n','factory-hub','exec','-i','deploy/windmill','--','sh','-ec','umask 077; cat > /admin/password'],input=password.read_bytes(),check=True)
"""

# Keep the installer's token files on the server-only volume. The worker
# containers can read release files but have no /admin mount.
SETUP = """set -eu
umask 077
for name in native-admin-token native-ui-token native-ui-scopes.json; do
  ln -sfn "/admin/$name" "/factory-data/$name"
done
python scripts/install-windmill-native.py --data /factory-data --base-url http://127.0.0.1:8000 --password-file /admin/password
"""

WORKERS = """
SELECT bool_or('factory-work' = ANY(custom_tags) AND NOT 'factory-control' = ANY(custom_tags))
   AND bool_or('factory-control' = ANY(custom_tags) AND NOT 'factory-work' = ANY(custom_tags))
FROM worker_ping WHERE ping_at > now() - interval '45 seconds';
"""

CHECK = """
from pathlib import Path
import httpx
url="http://ui:8787/api/w/factory/jobs/run_wait_result/p/f/factory/state"
with httpx.Client(timeout=60,trust_env=False) as client:
    if client.post(url,json={}).status_code != 401:
        raise SystemExit(1)
    token=Path("/admin/native-ui-token").read_text().strip()
    r=client.post(url,headers={"Authorization":"Bearer "+token},json={"payload":"{}"})
    r.raise_for_status()
    if "factories" not in r.json()["data"]:
        raise SystemExit(1)
"""


def initialize(ssh, source):
    seed = (source / "scripts/compose_admin.py").read_text()
    run(ssh, "python3 -", payload=(seed + "\n" + ADAPTER).encode())
    run(ssh, f"{K} exec -i deploy/windmill -- sh", payload=SETUP.encode())
