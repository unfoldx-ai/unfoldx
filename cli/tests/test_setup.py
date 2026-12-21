"""Exercise setup in an isolated home with the real CLI and HTTP device flow."""

import hashlib
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tomllib
from pathlib import Path
from unittest.mock import Mock

import pytest

from unfoldx_cli import __version__, setup
from unfoldx_cli.output import _human
from uv_index import make_index


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    uv = shutil.which("uv")
    assert uv, "setup tests require uv"
    make_index(tmp_path / "index")
    tools = tmp_path / "bin"
    tools.mkdir()
    (tools / Path(uv).name).symlink_to(uv)
    for key, value in {
        "HOME": tmp_path, "USERPROFILE": tmp_path, "PATH": tools,
        "UV_TOOL_DIR": tmp_path / "tools", "UV_TOOL_BIN_DIR": tools,
        "UV_FIND_LINKS": tmp_path / "index", "UV_CACHE_DIR": tmp_path / "cache",
        "UV_PYTHON": sys.executable, "UV_NO_INDEX": "1", "UV_OFFLINE": "1",
        "DISPLAY": ":0",
    }.items():
        monkeypatch.setenv(key, str(value))
    for key in ("CI", "SSH_CONNECTION", "WAYLAND_DISPLAY", "DSH_AGENTS_HOME"):
        monkeypatch.delenv(key, raising=False)
    for host in setup.HOSTS:
        if host.override:
            monkeypatch.delenv(host.override, raising=False)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    browser = Mock(return_value=True)
    monkeypatch.setattr("webbrowser.open", browser)
    return browser


def test_bundled_skill_matches_repository():
    skill = Path(setup.__file__).with_name("SKILL.md").read_bytes()
    assert skill == (Path(__file__).resolve().parents[2] / "skills/unfoldx/SKILL.md").read_bytes()
    assert hashlib.sha256(skill.replace(b"\r\n", b"\n")).hexdigest() in setup._OFFICIAL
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
    sandbox.assert_not_called()


def test_executable_and_custom_directory(cli, sandbox, tmp_path, monkeypatch):
    for name in ("cursor-agent", "kimi"):
        cmd = tmp_path / "bin" / name
        cmd.touch()
        cmd.chmod(0o755)
    state = tmp_path / "state"
    state.mkdir()
    monkeypatch.setenv("OPENCLAW_STATE_DIR", str(state))
    code, out, _ = cli("setup")
    assert code == 0 and out["data"]["hosts"] == ["Cursor", "OpenClaw", "Kimi Code"]
    assert (state / "skills/unfoldx/SKILL.md").is_file()
    assert not (tmp_path / ".claude").exists()


def test_backup_browser_and_repeat(cli, sandbox, tmp_path, platform):
    browser = sandbox
    target = tmp_path / ".claude/skills/unfoldx/SKILL.md"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"local edits")
    target.chmod(0o640)
    settings = tmp_path / ".claude/settings.json"
    settings.write_bytes(b'{"other":true}')
    code, out, err = cli("setup")
    assert code == 0 and "ABCD-EFGH" in err
    assert out["data"]["cli_status"] == "installed"
    browser.assert_called_once_with(platform.site + "/cli-authorize?code=ABCD-EFGH")
    backup = Path(out["data"]["skills"][1]["backup"])
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert "Restore:" in err and str(backup) in out["data"]["skills"][1]["restore"]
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
    browser = sandbox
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
    sandbox.assert_not_called()


def test_non_site_url_never_launched(cli, sandbox, platform):
    platform.site = "file:///tmp/example"
    assert cli("setup")[0] == 0
    sandbox.assert_not_called()


def test_uv_missing_still_configures_skill_and_login(cli, sandbox, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    code, out, err = cli("setup")
    assert code == 0 and "uv tool install" in err
    assert (tmp_path / ".agents/skills/unfoldx/SKILL.md").exists()
    assert out["data"]["authorization"]["logged_in"]


def test_backup_failure_preserves_original(cli, sandbox, tmp_path, monkeypatch):
    skill = tmp_path / ".agents/skills/unfoldx/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_bytes(b"original")
    monkeypatch.setattr(setup.tempfile, "NamedTemporaryFile", Mock(side_effect=PermissionError()))
    (tmp_path / ".claude").mkdir()
    code, out, err = cli("setup")
    assert code == 0 and "warning: skipping" in err
    assert out["data"]["skills"][0]["action"] == "skipped"
    assert skill.read_bytes() == b"original"
    assert (tmp_path / ".claude/skills/unfoldx/SKILL.md").is_file()
    sandbox.assert_called_once()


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
    assert code == 0 and out["data"]["skills"][1]["action"] == "skipped"
    assert not (tmp_path / "SKILL.md").exists()


def test_browser_approval_failure_can_resume(cli, sandbox, platform, tmp_path):
    original = platform.site
    sandbox.side_effect = KeyboardInterrupt
    from unfoldx_cli.main import main
    assert main(["setup"]) == 130
    target = tmp_path / ".agents/skills/unfoldx/SKILL.md"
    assert target.is_file()
    sandbox.side_effect = None
    code, out, _ = cli("setup")
    assert code == 0 and out["data"]["skills"][0]["action"] == "unchanged"
    sandbox.assert_called_with(original + "/cli-authorize?code=ABCD-EFGH")


def test_existing_mcp_provider(cli, sandbox, tmp_path, monkeypatch):
    monkeypatch.delenv("UNFOLDX_NO_KEYRING")
    subprocess.run(["uv", "tool", "install", "unfoldx-mcp", "--with-executables-from", "unfoldx",
                    "--with", "keyring"], check=True)
    receipt = tmp_path / "tools/unfoldx-mcp/uv-receipt.toml"
    original = receipt.read_bytes()
    code, out, _ = cli("setup")
    assert code == 0 and out["data"]["cli_status"] == "provided by unfoldx-mcp"
    assert (tmp_path / "test-keyring").is_file()
    assert not (tmp_path / "config/credentials.json").exists()
    assert "uv tool upgrade unfoldx-mcp" in _human(out["data"])[-1]
    assert cli("setup")[1]["data"]["authorization"]["reused"]
    assert receipt.read_bytes() == original and not (tmp_path / "tools/unfoldx").exists()
    assert (tmp_path / ".agents/skills/unfoldx/SKILL.md").is_file()
    sandbox.assert_called_once()


@pytest.mark.parametrize("version", ["0.11.4", __version__])
def test_real_uv_external_conflict(cli, sandbox, tmp_path, version):
    executable = tmp_path / "bin/unfoldx"
    source = Path(setup.__file__).resolve().parents[1]
    script = f"""#!/bin/sh
if [ "$1" = "--version" ]; then echo unfoldx {version}; exit 0; fi
PYTHONPATH={shlex.quote(str(source))} exec {shlex.quote(sys.executable)} -m unfoldx_cli "$@"
"""
    executable.write_text(script)
    executable.chmod(0o755)
    code, out, err = cli("setup")
    assert code == 0 and executable.read_text() == script
    if version == __version__:
        assert out["data"]["cli_status"] == "already installed"
    else:
        assert "pipx upgrade unfoldx" in err and "pip install --user" in err
    assert not (tmp_path / "tools/unfoldx/uv-receipt.toml").exists()
    assert (tmp_path / ".agents/skills/unfoldx/SKILL.md").is_file()
    sandbox.assert_called_once()


@pytest.mark.parametrize("pinned", [False, True])
def test_uv_preserves_keyring_and_extras(cli, sandbox, tmp_path, pinned):
    current = next((tmp_path / "index").glob(f"unfoldx-{__version__}-*.whl"))
    hidden = current.rename(tmp_path / current.name)
    req = "unfoldx[keychain]" + ("==0.11.4" if pinned else "")
    subprocess.run(["uv", "tool", "install", req, "--with", "keyring"], check=True)
    hidden.rename(current)
    code, out, err = cli("setup")
    assert code == 0
    if pinned:
        assert "uv tool upgrade" in err
        last = _human(out["data"])[-1]
        assert "version mismatch" in last and "uv tool upgrade" in last
    else:
        assert out["data"]["cli_status"] == "upgraded"
    tool = tmp_path / "tools/unfoldx"
    requirements = tomllib.loads((tool / "uv-receipt.toml").read_text())["tool"]["requirements"]
    assert any(r["name"] == "keyring" for r in requirements)
    assert any(r["name"] == "unfoldx" and r["extras"] == ["keychain"] for r in requirements)
    subprocess.run([tool / "bin/python", "-c", "import keyring"], check=True)
    expected = "0.11.4" if pinned else __version__
    assert subprocess.check_output(["unfoldx", "--version"], text=True).strip() == f"unfoldx {expected}"


@pytest.mark.parametrize("directory", [".claude", ".claude/skills"])
def test_dotfiles_directory(cli, sandbox, tmp_path, directory):
    real = tmp_path / "dotfiles"
    real.mkdir()
    link = tmp_path / directory
    link.parent.mkdir(exist_ok=True)
    link.symlink_to(real, target_is_directory=True)
    target = (tmp_path / ".claude/skills/unfoldx/SKILL.md").resolve()
    code, out, _ = cli("setup", "--dry-run")
    assert code == 0 and out["data"]["skills"][1]["path"] == str(target)
    assert not target.exists()
    assert cli("setup")[0] == 0
    assert link.is_symlink() and target.is_file()
    sandbox.assert_called_once()


@pytest.mark.parametrize("reason", ["no_tty", "ci", "flag"])
def test_skip_device_login(cli, sandbox, platform, monkeypatch, reason):
    if reason == "no_tty":
        monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    if reason == "ci":
        monkeypatch.setenv("CI", "true")
    code, out, err = cli("setup", *(["--no-login"] if reason == "flag" else []))
    assert code == 0 and out["data"]["authorization"]["skipped"]
    assert not platform.requests
    if reason != "flag":
        assert "UNFOLDX_TOKEN" in err
    sandbox.assert_not_called()


@pytest.mark.parametrize("reason", ["ssh", "headless"])
def test_manual_browser(cli, sandbox, monkeypatch, reason):
    if reason == "ssh":
        monkeypatch.setenv("SSH_CONNECTION", "example")
    else:
        monkeypatch.setattr(sys, "platform", "linux")
        monkeypatch.delenv("DISPLAY")
    code, out, err = cli("setup")
    assert code == 0 and "ABCD-EFGH" in err and out["data"]["authorization"]["logged_in"]
    sandbox.assert_not_called()


def test_new_skill_umask_and_dsh_root(cli, sandbox, tmp_path, monkeypatch):
    (tmp_path / ".dsh").mkdir()
    monkeypatch.setenv("DSH_AGENTS_HOME", str(tmp_path / "shared"))
    old = os.umask(0o027)
    try:
        assert cli("setup")[0] == 0
    finally:
        os.umask(old)
    for root in (".agents", "shared"):
        assert stat.S_IMODE((tmp_path / root / "skills/unfoldx/SKILL.md").stat().st_mode) == 0o640


def test_concurrent_same_content_no_backup(tmp_path):
    target = tmp_path / "SKILL.md"
    target.write_bytes(b"new")
    row = {"action": "backup_and_update"}
    setup._write(target, b"new", b"old", row, Mock())
    assert row == {"action": "unchanged"}
    assert list(tmp_path.iterdir()) == [target]


def test_external_file_link_isolated_from_other_hosts(cli, sandbox, tmp_path):
    dest = tmp_path / "external"
    dest.write_bytes(b"mine")
    path = tmp_path / ".claude/skills/unfoldx/SKILL.md"
    path.parent.mkdir(parents=True)
    path.symlink_to(dest)
    (tmp_path / ".cursor").mkdir()
    for args in [("setup", "--dry-run"), ("setup",)]:
        code, out, err = cli(*args)
        assert code == 0 and "warning: skipping" in err
        assert out["data"]["skills"][1]["action"] == "skipped"
    assert dest.read_bytes() == b"mine" and path.is_symlink()
    assert (tmp_path / ".cursor/skills/unfoldx/SKILL.md").is_file()
    sandbox.assert_called_once()


def test_official_update_and_local_edit(tmp_path, monkeypatch):
    previous = b"version: 0.11.4\nofficial\n"
    monkeypatch.setattr(setup, "_OFFICIAL", {setup.hashlib.sha256(previous).hexdigest()})
    target = tmp_path / "unfoldx/SKILL.md"
    target.parent.mkdir()
    target.write_bytes(previous)
    assert setup._skills([target], False, Mock())[0]["action"] == "update"
    assert not list(target.parent.glob("*.bak"))
    target.write_bytes(previous + b"custom")
    row = setup._skills([target], False, Mock())[0]
    assert row["action"] == "backup_and_update"
    subprocess.run(shlex.split(row["restore"]), check=True)
    assert target.read_bytes() == previous + b"custom"


def test_tool_bin_outside_path(cli, sandbox, tmp_path, monkeypatch):
    monkeypatch.setenv("UV_TOOL_BIN_DIR", str(tmp_path / "not-on-path"))
    code, out, err = cli("setup", "--no-login")
    assert code == 0 and out["data"]["cli_status"] == "installed"
    assert "uv tool update-shell" in err
    assert (tmp_path / "not-on-path/unfoldx").is_file()


@pytest.mark.parametrize("preview", [False, True])
def test_no_usable_skill(cli, sandbox, tmp_path, preview):
    target = tmp_path / ".agents/skills/unfoldx"
    target.parent.mkdir(parents=True)
    target.symlink_to(tmp_path, target_is_directory=True)
    code, out, _ = cli("setup", *(["--dry-run"] if preview else []))
    assert code == 6 and out["ok"] is False
    assert out["error"]["code"] == "no_skill_target"
    assert out["error"]["details"]["skills"][0]["action"] == "skipped"
    sandbox.assert_not_called()


def test_tool_list_stderr_is_quiet(sandbox, capfd):
    from unfoldx_cli.setup_cli import _managed_cli
    assert _managed_cli(shutil.which("uv")) is None
    assert capfd.readouterr().err == ""


NOT_LOGGED_IN = ('{"ok":false,"error":{"type":"auth_failed","code":"not_logged_in",'
                 '"message":"Not logged in","retryable":false}}')


def _installed_shim(tmp_path, replies):
    """A current CLI on PATH that answers each subcommand with a canned envelope and logs the call."""
    tool = tmp_path / "bin/unfoldx"
    branches = "".join(f'if [ "$1" = {shlex.quote(cmd)} ]; then echo {shlex.quote(reply)}; exit 3; fi\n'
                       for cmd, reply in replies.items())
    tool.write_text(f"""#!/bin/sh
if [ "$1" = "--version" ]; then echo unfoldx {__version__}; exit 0; fi
echo "$1" >> "$HOME/calls"
{branches}exit 3
""")
    tool.chmod(0o755)
    return tmp_path / "calls"


@pytest.mark.parametrize("reply, exit_code, error_code", [
    ('{"ok":false}', 3, "installed_login_failed"),
    ('{"ok":false,"error":{"type":"timeout","code":"login_expired","message":"expired"}}', 8, "login_expired"),
])
def test_installed_login_failure_never_falls_back(cli, sandbox, tmp_path, platform, reply, exit_code, error_code):
    calls = _installed_shim(tmp_path, {"whoami": NOT_LOGGED_IN, "login": reply})
    code, out, _ = cli("setup")
    assert code == exit_code and out["error"]["code"] == error_code
    assert calls.read_text().splitlines() == ["whoami", "login"]
    assert not platform.requests
    sandbox.assert_not_called()


@pytest.mark.parametrize("error, relayed", [
    ({"type": "rate_limited", "code": "device_rate_limited", "message": "slow down", "retryable": True,
      "retry_after_sec": 42, "outcome": "not_started", "details": {"limit": 1}}, None),
    ({"type": "rate_limited", "code": "device_rate_limited", "message": "slow down", "retryable": "yes",
      "retry_after_sec": "42", "outcome": 5, "details": [1]},
     {"retryable": False, "retry_after_sec": None, "outcome": None, "details": None}),
])
def test_installed_login_error_fields_relayed(cli, sandbox, tmp_path, platform, error, relayed):
    reply = json.dumps({"schema": "unfoldx.v2", "ok": False, "error": error})
    _installed_shim(tmp_path, {"whoami": NOT_LOGGED_IN, "login": reply})
    code, out, _ = cli("setup")
    assert code == 4
    assert out["error"] == {**error, **(relayed or {})}
    assert not platform.requests


def _real_installed_cli(tmp_path):
    """The real CLI from this checkout on PATH, holding a file credential, logging each subcommand."""
    source = Path(setup.__file__).resolve().parents[1]
    tool = tmp_path / "bin/unfoldx"
    tool.write_text(f"""#!/bin/sh
if [ "$1" = "--version" ]; then echo unfoldx {__version__}; exit 0; fi
echo "$1" >> "$HOME/calls"
PYTHONPATH={shlex.quote(str(source))} exec {shlex.quote(sys.executable)} -m unfoldx_cli "$@"
""")
    tool.chmod(0o755)
    store = tmp_path / "config/credentials.json"
    store.parent.mkdir(exist_ok=True)
    return tmp_path / "calls", store


@pytest.mark.parametrize("me_error, exit_code, error", [
    ((403, "auth_failed", "insufficient_scope", {}), 3, {"code": "insufficient_scope"}),
    ((429, "rate_limited", "rate_limited", {"retryable": True, "retry_after_sec": 42, "details": {"limit": 1}}),
     4, {"code": "rate_limited", "retry_after_sec": 42, "details": {"limit": 1}}),
])
def test_installed_whoami_error_never_starts_device_login(cli, sandbox, tmp_path, platform, me_error, exit_code, error):
    from fake_platform import TOKEN
    calls, store = _real_installed_cli(tmp_path)
    store.write_text(json.dumps({"tokens": {platform.base + "/api": TOKEN}}))
    platform.me_error = me_error
    code, out, _ = cli("setup")
    assert code == exit_code
    assert {key: out["error"][key] for key in error} == error
    assert calls.read_text().splitlines() == ["whoami"]
    assert [path for _, path, _ in platform.requests] == ["/api/v2/me"]
    sandbox.assert_not_called()


def test_installed_whoami_request_timeout(cli, sandbox, tmp_path, platform):
    from fake_platform import TOKEN
    calls, store = _real_installed_cli(tmp_path)
    store.write_text(json.dumps({"tokens": {platform.base + "/api": TOKEN}}))
    platform.stalls = 1
    code, out, _ = cli("setup", "--timeout", "0.5")
    assert code == 8 and out["error"]["code"] == "request_timeout"
    assert calls.read_text().splitlines() == ["whoami"]
    assert "/api/v2/auth/device" not in [path for _, path, _ in platform.requests]
    sandbox.assert_not_called()


def test_installed_whoami_rejected_credential_logs_in_again(cli, sandbox, tmp_path, platform):
    calls, store = _real_installed_cli(tmp_path)
    store.write_text(json.dumps({"tokens": {platform.base + "/api": "expired"}}))
    code, out, _ = cli("setup")
    assert code == 0 and out["data"]["authorization"] == {"logged_in": True, "reused": False}
    assert calls.read_text().splitlines() == ["whoami", "login"]
    assert ("POST", "/api/v2/auth/device") in [(m, path) for m, path, _ in platform.requests]


@pytest.mark.parametrize("reply, exit_code, error_code", [
    (None, 8, "installed_whoami_timeout"),
    ('{"ok":false,"error":{"type":"timeout","code":"request_timeout","message":"Request timed out."}}',
     8, "request_timeout"),
    ("not json", 6, "installed_whoami_failed"),
    ('{"ok":false,"error":{"type":"auth_failed","code":"insufficient_scope","message":""}}', 3, "insufficient_scope"),
    ('{"ok":false,"error":{"type":"auth_failed","code":"account_suspended","message":"suspended"}}',
     3, "account_suspended"),
])
def test_installed_whoami_failure_is_reported(cli, sandbox, tmp_path, platform, monkeypatch, reply, exit_code, error_code):
    if reply is None:
        monkeypatch.setattr(setup, "_PROBE_GRACE_SEC", 0)
        sleep = shutil.which("sleep", path=os.defpath)  # the sandbox PATH holds only uv
        tool = tmp_path / "bin/unfoldx"
        tool.write_text(f"""#!/bin/sh
if [ "$1" = "--version" ]; then echo unfoldx {__version__}; exit 0; fi
echo "$1" >> "$HOME/calls"
exec {sleep} 30
""")
        tool.chmod(0o755)
        calls = tmp_path / "calls"
    else:
        calls = _installed_shim(tmp_path, {"whoami": reply})
    code, out, _ = cli("setup", "--timeout", "1")
    assert code == exit_code and out["error"]["code"] == error_code, out
    assert calls.read_text().splitlines() == ["whoami"]
    assert not platform.requests
    sandbox.assert_not_called()


@pytest.mark.parametrize("version, mismatch", [("0.11.4", True), (__version__, False), (None, False)])
def test_uv_failure_hint_only_for_old_cli(cli, sandbox, tmp_path, version, mismatch):
    bin_dir = tmp_path / "bin"
    (bin_dir / "uv").unlink()
    (bin_dir / "uv").write_text("#!/bin/sh\necho broken >&2\nexit 2\n")
    # None: a CLI whose --version fails, so its version is unknown rather than old.
    (bin_dir / "unfoldx").write_text(f"#!/bin/sh\necho unfoldx {version}\n" if version else "#!/bin/sh\nexit 1\n")
    for name in ("uv", "unfoldx"):
        (bin_dir / name).chmod(0o755)
    code, out, err = cli("setup", "--no-login")
    assert code == 0 and out["data"]["cli_status"] == "warning: check installation"
    assert bool(out["data"]["upgrade_hint"]) is mismatch
    assert ("version mismatch" in _human(out["data"])[-1]) is mismatch
    assert ("version probe failed" in err) is (version is None)


@pytest.mark.parametrize("owner, uv_works", [("unfoldx-mcp", True), ("unfoldx", False)])
def test_unknown_managed_version_gets_no_upgrade_hint(monkeypatch, owner, uv_works):
    from unfoldx_cli import setup_cli
    emit = Mock()
    monkeypatch.setattr(setup_cli.shutil, "which", lambda name, **_: "/uv" if name == "uv" else None)
    monkeypatch.setattr(setup_cli, "_managed_cli", lambda uv: (owner, "/tools/unfoldx"))
    monkeypatch.setattr(setup_cli, "_version", lambda executable: None)
    if not uv_works:
        monkeypatch.setattr(setup_cli.subprocess, "run", Mock(side_effect=subprocess.CalledProcessError(2, "uv")))
    installation = setup_cli._install_cli(emit)
    assert installation.executable == "/tools/unfoldx" and installation.upgrade_hint is None
    assert any("version probe failed" in call.args[0] for call in emit.note.call_args_list)


@pytest.mark.parametrize("scenario", ["fresh", "existing_tool", "uv_first", "unknown"])
def test_older_cli_earlier_on_path(cli, sandbox, tmp_path, monkeypatch, scenario):
    if scenario == "existing_tool":
        subprocess.run(["uv", "tool", "install", "unfoldx"], check=True)
    old = tmp_path / "old-bin"
    old.mkdir()
    (old / "unfoldx").write_text("#!/bin/sh\nexit 1\n" if scenario == "unknown" else "#!/bin/sh\necho unfoldx 0.11.4\n")
    (old / "unfoldx").chmod(0o755)
    uv_bin = tmp_path / "bin"
    path = [uv_bin, old] if scenario == "uv_first" else [old, uv_bin]
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, path)))
    code, out, err = cli("setup", "--no-login")
    assert code == 0
    assert out["data"]["cli_status"] == {"existing_tool": "already installed"}.get(scenario, "installed")
    assert ("its version is unknown" in err) is (scenario == "unknown")
    shadowed = scenario in ("fresh", "existing_tool")
    assert ("PATH runs unfoldx 0.11.4" in err) is shadowed
    if shadowed:
        assert str(old / "unfoldx") in err and str(uv_bin / "unfoldx") in err
        assert f"Move {uv_bin} ahead of {old}" in err
    assert subprocess.check_output([uv_bin / "unfoldx", "--version"], text=True).strip() == f"unfoldx {__version__}"
