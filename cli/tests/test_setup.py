"""Exercise setup in an isolated home with the real CLI and HTTP device flow."""

from pathlib import Path
from unittest.mock import Mock

import pytest

from unfoldx_cli import __version__, setup


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    for host in setup.HOSTS:
        if host.override:
            monkeypatch.delenv(host.override, raising=False)
    install = Mock()
    browser = Mock(return_value=True)
    monkeypatch.setattr(setup, "_install_cli", install)
    monkeypatch.setattr("webbrowser.open", browser)
    return install, browser


def test_bundled_skill_matches_repository():
    skill = Path(setup.__file__).with_name("SKILL.md").read_bytes()
    assert skill == (Path(__file__).resolve().parents[2] / "skills/unfoldx/SKILL.md").read_bytes()
    assert f"version: {__version__}".encode() in skill


def test_preview_all_hosts(cli, sandbox, tmp_path, platform):
    for name in (".claude", ".codex", ".cursor", ".gemini", ".workbuddy", ".openclaw",
                 ".qwen", ".kimi-code", ".dsh"):
        (tmp_path / name).mkdir()
    before = list(tmp_path.rglob("*"))
    code, out, _ = cli("setup", "--dry-run")
    assert code == 0 and out["data"]["dry_run"]
    assert out["data"]["hosts"] == ["Claude Code", "Codex", "Cursor", "Gemini CLI", "WorkBuddy",
                                    "OpenClaw", "Qwen", "Kimi Code", "DeepSeek Harness"]
    assert {Path(row["path"]).relative_to(tmp_path).parts[0] for row in out["data"]["skills"]} == {
        ".agents", ".claude", ".cursor", ".workbuddy", ".openclaw"}
    assert list(tmp_path.rglob("*")) == before
    assert not platform.requests
    for mock in sandbox:
        mock.assert_not_called()


def test_executable_and_custom_directory(cli, sandbox, tmp_path, monkeypatch):
    monkeypatch.setattr(setup.shutil, "which", lambda cmd: cmd in ("cursor-agent", "kimi"))
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setenv("OPENCLAW_STATE_DIR", str(state))
    code, out, _ = cli("setup")
    assert code == 0 and out["data"]["hosts"] == ["Cursor", "OpenClaw", "Kimi Code"]
    assert (state / "skills/unfoldx/SKILL.md").is_file()
    assert not (tmp_path / ".claude").exists()


def test_backup_browser_and_repeat(cli, sandbox, tmp_path, platform):
    install, browser = sandbox
    target = tmp_path / ".claude/skills/unfoldx/SKILL.md"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"local edits")
    settings = tmp_path / ".claude/settings.json"
    settings.write_bytes(b'{"other":true}')
    code, out, err = cli("setup")
    assert code == 0 and "ABCD-EFGH" in err
    install.assert_called_once_with(f"unfoldx=={__version__}")
    browser.assert_called_once_with(platform.site + "/cli-authorize?code=ABCD-EFGH")
    backup = Path(out["data"]["skills"][1]["backup"])
    assert backup.read_bytes() == b"local edits"
    assert settings.read_bytes() == b'{"other":true}'
    assert target.read_bytes() == Path(setup.__file__).with_name("SKILL.md").read_bytes()
    first = target.stat().st_mtime_ns
    code, out, _ = cli("setup")
    assert code == 0 and out["data"]["authorization"]["reused"]
    assert all(row["action"] == "unchanged" for row in out["data"]["skills"])
    assert target.stat().st_mtime_ns == first
    assert list(target.parent.glob("*.bak")) == [backup]
    browser.assert_called_once()


def test_headless_and_expired_token(cli, sandbox, tmp_path, platform):
    _, browser = sandbox
    browser.side_effect = OSError("no display")
    store = tmp_path / "config/credentials.json"
    store.parent.mkdir()
    store.write_text('{"tokens":{"' + platform.base + '/api":"expired"}}')
    code, out, err = cli("setup")
    assert code == 0 and not out["data"]["hosts"] and "ABCD-EFGH" in err
    assert (tmp_path / ".agents/skills/unfoldx/SKILL.md").is_file()
    browser.assert_called_once()


def test_invalid_env_token_is_not_masked(cli, sandbox, monkeypatch):
    monkeypatch.setenv("UNFOLDX_TOKEN", "invalid")
    assert cli("setup")[0] == 3
    sandbox[1].assert_not_called()


def test_non_site_url_never_launched(cli, sandbox, platform):
    platform.site = "file:///tmp/example"
    assert cli("setup")[0] == 0
    sandbox[1].assert_not_called()


def test_uv_failure_stops_before_skill_and_auth(cli, tmp_path, monkeypatch, platform):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(setup.shutil, "which", lambda cmd: None)
    code, out, _ = cli("setup")
    assert code == 6 and out["error"]["code"] == "install_failed"
    assert not (tmp_path / ".agents").exists() and not platform.requests


def test_backup_failure_preserves_original(cli, sandbox, tmp_path, monkeypatch):
    skill = tmp_path / ".agents/skills/unfoldx/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_bytes(b"original")
    monkeypatch.setattr(setup.tempfile, "NamedTemporaryFile", Mock(side_effect=PermissionError()))
    assert cli("setup")[0] != 0
    assert skill.read_bytes() == b"original"
    sandbox[1].assert_not_called()


def test_shared_link_deduplicated_and_unrelated_link_refused(cli, sandbox, tmp_path):
    shared = tmp_path / ".agents/skills/unfoldx"
    shared.mkdir(parents=True)
    link = tmp_path / ".claude/skills/unfoldx"
    link.parent.mkdir(parents=True)
    link.symlink_to(shared, target_is_directory=True)
    code, out, _ = cli("setup")
    assert code == 0 and link.is_symlink() and (link / "SKILL.md").exists()
    assert len(out["data"]["skills"]) == 1
    link.unlink()
    link.symlink_to(tmp_path, target_is_directory=True)
    code, out, _ = cli("setup")
    assert code == 6 and out["error"]["code"] == "linked_skill"
    assert not (tmp_path / "SKILL.md").exists()


def test_uv_install_pinned_without_force(monkeypatch):
    monkeypatch.setattr(setup.shutil, "which", lambda cmd: "/path with spaces/uv")
    run = Mock(return_value=Mock(returncode=1))
    monkeypatch.setattr(setup.subprocess, "run", run)
    with pytest.raises(setup.UnfoldxError, match="Could not install"):
        setup._install_cli(f"unfoldx=={__version__}")
    run.assert_called_once_with(["/path with spaces/uv", "tool", "install", f"unfoldx=={__version__}"],
                                stdout=setup.subprocess.DEVNULL)


def test_browser_approval_failure_can_resume(cli, sandbox, platform, tmp_path):
    original = platform.site
    sandbox[1].side_effect = KeyboardInterrupt
    from unfoldx_cli.main import main
    assert main(["setup"]) == 130
    target = tmp_path / ".agents/skills/unfoldx/SKILL.md"
    assert target.is_file()
    sandbox[1].side_effect = None
    code, out, _ = cli("setup")
    assert code == 0 and out["data"]["skills"][0]["action"] == "unchanged"
    sandbox[1].assert_called_with(original + "/cli-authorize?code=ABCD-EFGH")
