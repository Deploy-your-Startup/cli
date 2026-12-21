"""Public onboarding with a local stand-in for the authenticated GitHub account."""

import os
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli.startup import cli

GH = """#!/usr/bin/env python3
import os,json,sys,subprocess
from pathlib import Path
args = sys.argv[1:]
repo=Path.home() / 'factory-artifacts.git'
mode=os.environ['MODE']
if args[0]=='api' and 'user' in args:
    print('other' if mode=='other' else 'person')
elif args[0]=='api' and args[1]=='repos/person/factory-artifacts':
    if mode=='denied':
        sys.exit('HTTP 403')
    if not repo.exists():
        sys.exit('HTTP 404')
    print(json.dumps(dict(id=9 if mode=='replaced' else 1, full_name='person/factory-artifacts',
        visibility='public' if mode=='public' else 'private', permissions=dict(push=mode!='readonly'))))
elif args[:2]==['repo','create']:
    assert args[2:]==['person/factory-artifacts','--private','--add-readme']
    assert not repo.exists()
    subprocess.run(['git','init','--bare',repo],check=True)
    (Path.home() / 'created').touch()
elif args[:2]==['repo','clone']:
    sys.exit('Hub boundary')
else:
    assert 'startup-factory-hub' in str(args)
"""


@pytest.mark.parametrize(
    "mode", ["ok", "denied", "public", "readonly", "replaced", "other", "local"]
)
def test_artifact_onboarding(tmp_path: Path, monkeypatch, mode):
    # GIVEN a portfolio and an external GitHub boundary, with no Hub installed yet
    hub = tmp_path / "portfolio"
    hub.mkdir()
    (hub / ".startup-factory.yml").write_text("schema: 1\n")
    (hub / ".copier-answers.yml").write_text(
        "_src_path: https://github.com/Deploy-your-Startup/startup-factory-template.git\n"
    )
    (hub / "projects.yaml").write_text("projects: []\n")
    for tool, body in (("gh", GH), ("docker", "#!/bin/sh\nexit 1\n")):
        binary = tmp_path / tool
        binary.write_text(body)
        binary.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MODE", "denied" if mode == "denied" else "ok")
    args = ["factory", "onboard", "--hub-only", "--project-dir", str(hub)]
    runner = CliRunner()
    # WHEN GitHub is explicitly selected THEN only a missing private repo can be created
    first = runner.invoke(
        cli, [*args, "--artifact-storage", "local" if mode == "local" else "github"]
    )
    if mode == "denied":
        assert "Cannot verify" in first.output
        assert not (tmp_path / "created").exists()
        return
    assert (tmp_path / "created").exists() == (mode != "local"), first.output
    assert "Local Factory setup failed" in first.output
    # WHEN resuming THEN recheck account, identity, visibility and permissions before launch
    monkeypatch.setenv("MODE", mode)
    resumed = runner.invoke(cli, args)
    if mode in ("ok", "local"):
        assert "Local Factory setup failed" in resumed.output
    elif mode == "other":
        assert "Sign in as the Factory owner" in resumed.output
    else:
        assert "same private, writable" in resumed.output
    assert (
        "already has a different"
        in runner.invoke(
            cli, [*args, "--artifact-storage", "github" if mode == "local" else "local"]
        ).output
    )
