import click
import pytest

from cli import factory_preview


def test_preview_is_opt_in_persistent_and_uses_an_isolated_service(
    tmp_path, monkeypatch
):
    (tmp_path / ".local").mkdir()
    calls = []
    image = "a" * 64
    monkeypatch.setattr(
        factory_preview.subprocess, "check_output", lambda *a, **k: image + "\n" + image
    )
    monkeypatch.setattr(
        factory_preview.subprocess, "run", lambda cmd, **kw: calls.append((cmd, kw))
    )
    env = {"COMPOSE_PROJECT_NAME": "test", "COMPOSE_FILE": "private.yaml"}
    factory_preview.start_preview(tmp_path, env)
    assert not calls
    with pytest.raises(click.ClickException):
        factory_preview.start_preview(tmp_path, dict(env, FACTORY_PREVIEW_PORT="443"))
    factory_preview.start_preview(tmp_path, dict(env, FACTORY_PREVIEW_PORT="19093"))
    factory_preview.start_preview(tmp_path, env)
    assert len(calls) == 2
    for cmd, kw in calls:
        assert "compose.preview.yaml" in cmd and "private.yaml" not in cmd
        assert kw["env"]["COMPOSE_PROJECT_NAME"] == "test-preview"
        assert kw["env"]["FACTORY_PREVIEW_PORT"] == "19093"
    assert image in (tmp_path / ".local/preview-runtime.yaml").read_text()
