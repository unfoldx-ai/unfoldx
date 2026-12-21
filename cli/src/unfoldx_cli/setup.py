"""Install the bundled skill without editing any host's settings or MCP registry."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .api import ApiClient
from .commands import device_login
from .config import Settings
from .credentials import load_token
from .errors import EXIT_OK, UnfoldxError
from .output import Emitter


@dataclass(frozen=True)
class Host:
    name: str
    commands: tuple[str, ...]
    directory: str
    override: str | None = None
    shared: bool = False


HOSTS = (
    Host("Claude Code", ("claude",), ".claude", "CLAUDE_CONFIG_DIR"),
    Host("Codex", ("codex",), ".codex", "CODEX_HOME", shared=True),
    Host("Cursor", ("cursor", "cursor-agent"), ".cursor"),
    Host("Gemini CLI", ("gemini",), ".gemini", shared=True),
    Host("WorkBuddy", ("workbuddy", "WorkBuddy"), ".workbuddy"),
    Host("OpenClaw", ("openclaw",), ".openclaw", "OPENCLAW_STATE_DIR"),
    Host("Qwen", ("qwen",), ".qwen", shared=True),
    Host("Kimi Code", ("kimi", "kimi-code"), ".kimi-code", "KIMI_CODE_HOME", shared=True),
    Host("DeepSeek Harness", ("dsh",), ".dsh", "DSH_HOME", shared=True),
)


def _targets(home: Path) -> tuple[list[str], list[Path]]:
    shared = home / ".agents"
    roots = [shared]
    detected = []
    for host in HOSTS:
        override = os.environ.get(host.override) if host.override else None
        root = Path(override).expanduser() if override else home / host.directory
        if not root.is_dir() and not any(shutil.which(cmd) for cmd in host.commands):
            continue
        detected.append(host.name)
        if not root.is_absolute():
            raise UnfoldxError("environment", f"Use an absolute path for {host.override}.")
        if not host.shared:
            roots.append(root)
    paths = [root / "skills" / "unfoldx" / "SKILL.md" for root in dict.fromkeys(roots)]
    # npx skills can link host directories to the shared installation.
    # Update the shared file once and leave those links intact.
    unique = [paths[0]]
    for path in paths[1:]:
        try:
            linked = path.resolve() == paths[0].resolve()
        except (RuntimeError, OSError):
            linked = False  # let the preflight check report a broken or circular link
        if not linked:
            unique.append(path)
    return detected, unique


def _read(path: Path) -> bytes | None:
    # A previous skills installer may have linked the whole skill directory.
    # Never follow that link for writes or replace the link itself.
    if any(p.is_symlink() for p in (path, *path.parents[:3])):
        raise UnfoldxError("environment", f"Linked skill path: {path}. Manage it with its original installer.",
                           code="linked_skill")
    if path.exists() and not path.is_file():
        raise UnfoldxError("environment", f"Expected a file at {path}.", code="invalid_skill")
    return path.read_bytes() if path.exists() else None


def _write(path: Path, content: bytes, previous: bytes | None) -> Path | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if previous is not None:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix="SKILL.md.", suffix=".bak", delete=False) as f:
            f.write(previous)
            backup = Path(f.name)
    temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with temp:
            temp.write(content)
        if _read(path) != previous:
            raise UnfoldxError("environment", f"Skill changed during setup: {path}. Retry setup.")
        Path(temp.name).replace(path)
    finally:
        Path(temp.name).unlink(missing_ok=True)
    return backup


def _install_cli(requirement: str) -> None:
    # uvx itself is ephemeral. Let uv manage the persistent executable and
    # refuse conflicts with tools owned by other packages (never use --force).
    uv = shutil.which("uv")
    if not uv or subprocess.run([uv, "tool", "install", requirement], stdout=subprocess.DEVNULL).returncode:
        raise UnfoldxError("environment", f"Could not install {requirement} with uv. Check uv and tool ownership.",
                           code="install_failed")


def _authorize(settings: Settings, emit: Emitter) -> dict:
    token = load_token(settings.api_base)
    if token:
        try:
            ApiClient(settings.api_base, token, settings.timeout_sec, client="cli").get("/v2/me")
            return {"logged_in": True, "reused": True}
        except UnfoldxError as exc:
            if (exc.type != "auth_failed" or exc.code == "insufficient_scope"
                    or os.environ.get("UNFOLDX_TOKEN")):
                raise
    return device_login(None, settings, emit, open_browser=True)


def cmd_setup(args, settings: Settings, emit: Emitter) -> int:
    hosts, targets = _targets(Path.home())
    skill = Path(__file__).with_name("SKILL.md").read_bytes()
    planned = {path: _read(path) for path in targets}
    requirement = f"unfoldx=={__version__}"
    actions = []
    for path, old in planned.items():
        action = "create" if old is None else "backup_and_update"
        actions.append({"path": str(path), "action": "unchanged" if old == skill else action})
    report = {"dry_run": args.dry_run, "cli": requirement, "hosts": hosts, "skills": actions,
              "authorization": "verify or open browser"}
    if not args.dry_run:
        _install_cli(requirement)
        for action, (path, old) in zip(actions, planned.items()):
            if skill != old:
                backup = _write(path, skill, old)
                if backup:
                    action["backup"] = str(backup)
                    emit.note(f"Backup: {backup}")
        emit.note("CLI and skill installed. If authorization fails, rerun setup.")
        report["authorization"] = _authorize(settings, emit)
    emit.result(report)
    return EXIT_OK
