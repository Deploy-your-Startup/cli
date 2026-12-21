"""Private single-node resources for synthetic Hub trials."""

from cli.remote_factory.images import ENGINE, UI

NS = "factory-hub"


def resource(kind, name, spec, api="v1"):
    return {
        "apiVersion": api,
        "kind": kind,
        "metadata": {"name": name, "namespace": NS},
        "spec": spec,
    }


def storage(name):
    return resource(
        "PersistentVolumeClaim",
        name,
        {
            "accessModes": ["ReadWriteOnce"],
            "resources": {"requests": {"storage": "4Gi"}},
        },
    )


def network():
    dns = {
        "namespaceSelector": {
            "matchLabels": {"kubernetes.io/metadata.name": "kube-system"}
        },
        "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
    }
    local = {"podSelector": {}}
    return resource(
        "NetworkPolicy",
        "internal",
        {
            "podSelector": {},
            "policyTypes": ["Ingress", "Egress"],
            "ingress": [{"from": [local]}],
            "egress": [
                {"to": [local]},
                {
                    "to": [dns],
                    "ports": [{"protocol": p, "port": 53} for p in ("TCP", "UDP")],
                },
            ],
        },
        "networking.k8s.io/v1",
    )


def workload(name, image, env, memory, *, port=None, mounts=None, key=None):
    labels = {"app": name}
    container = {
        "name": name,
        "image": image,
        "imagePullPolicy": "Never" if image in (ENGINE, UI) else "IfNotPresent",
        "env": [{"name": k, "value": v} for k, v in env.items()],
        "resources": {
            "requests": {"memory": "64Mi", "cpu": "25m"},
            "limits": {"memory": f"{memory}Mi", "cpu": "1200m"},
        },
        "securityContext": {"allowPrivilegeEscalation": False},
    }
    if key:
        container["env"].append(
            {
                "name": key,
                "valueFrom": {"secretKeyRef": {"name": "db-access", "key": key}},
            }
        )
    pod = {
        "automountServiceAccountToken": False,
        "enableServiceLinks": False,
        "containers": [container],
        "securityContext": {"seccompProfile": {"type": "RuntimeDefault"}},
    }
    if mounts:
        pod["volumes"] = [
            {"name": v, "persistentVolumeClaim": {"claimName": v}} for v in mounts
        ]
        container["volumeMounts"] = [
            {"name": k, "mountPath": v} for k, v in mounts.items()
        ]
    if port:
        yield resource(
            "Service",
            name,
            {"type": "ClusterIP", "selector": labels, "ports": [{"port": port}]},
        )
        container["readinessProbe"] = {"tcpSocket": {"port": port}, "periodSeconds": 3}
    yield resource(
        "Deployment",
        name,
        {
            "replicas": 1,
            "strategy": {"type": "Recreate"},
            "selector": {"matchLabels": labels},
            "template": {"metadata": {"labels": labels}, "spec": pod},
        },
        "apps/v1",
    )


def backend():
    yield network()
    for name in ("pg", "factory", "admin"):
        yield storage(name)
    yield from workload(
        "db",
        "postgres:18.6",
        {"POSTGRES_DB": "windmill"},
        600,
        port=5432,
        mounts={"pg": "/var/lib/postgresql"},
        key="POSTGRES_PASSWORD",
    )
    yield from workload(
        "windmill",
        ENGINE,
        {
            "MODE": "server",
            "BASE_URL": "http://windmill:8000",
            "CUSTOM_TAGS": "factory-work,factory-control",
            "HOME": "/tmp",
        },
        650,
        port=8000,
        mounts={"factory": "/factory-data", "admin": "/admin"},
        key="DATABASE_URL",
    )


def frontend():
    for name, tag in (
        ("control", "factory-control,flow,dependency"),
        ("worker", "factory-work"),
    ):
        env = {
            "MODE": "worker",
            "WORKER_GROUP": "factory-control" if name == "control" else "default",
            "FORCE_WORKER_TAGS": tag,
            "NUM_WORKERS": "1",
            "DISABLE_NSJAIL": "true",
            "ENABLE_UNSHARE_PID": "false",
            "BASE_INTERNAL_URL": "http://windmill:8000",
        }
        yield from workload(
            name,
            ENGINE,
            env,
            450 if name == "control" else 768,
            mounts={"factory": "/factory-data"},
            key="DATABASE_URL",
        )
    yield from workload("ui", UI, {}, 160, port=8787)
