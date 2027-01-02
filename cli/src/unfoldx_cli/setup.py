"""Install the bundled skill without editing any host's settings or MCP registry."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .api import ApiClient
from .commands import device_login, open_login_url
from .config import Settings
from .credentials import load_token
from .errors import ERROR_TYPE_EXIT_CODES, EXIT_OK, UnfoldxError
from .output import Emitter
from .setup_cli import Installation, install_cli


@dataclass(frozen=True)
class Host:
    name: str
    commands: tuple[str, ...]
    directory: str
    override: str | None = None
    shared: bool = False
    shared_override: str | None = None


HOSTS = (
    Host("Claude Code", ("claude",), ".claude", "CLAUDE_CONFIG_DIR"),
    Host("Codex", ("codex",), ".codex", "CODEX_HOME", shared=True),
    Host("Cursor", ("cursor", "cursor-agent"), ".cursor"),
    Host("Gemini CLI", ("gemini",), ".gemini", shared=True),
    Host("WorkBuddy", ("workbuddy", "WorkBuddy"), ".workbuddy"),
    Host("OpenClaw", ("openclaw",), ".openclaw", "OPENCLAW_STATE_DIR"),
    Host("Qwen", ("qwen",), ".qwen", shared=True),
    Host("Kimi Code", ("kimi", "kimi-code"), ".kimi-code", "KIMI_CODE_HOME", shared=True),
    Host("DeepSeek Harness", ("dsh",), ".dsh", "DSH_HOME", shared=True, shared_override="DSH_AGENTS_HOME"),
)


def _targets(home: Path, emit: Emitter) -> tuple[list[str], list[Path]]:
    shared = home / ".agents"
    roots = [shared]
    detected = []
    for host in HOSTS:
        try:
            override = os.environ.get(host.override) if host.override else None
            root = Path(override).expanduser() if override else home / host.directory
            shared_home = os.getenv(host.shared_override, "").strip() if host.shared_override else ""
            if not shared_home and not root.is_dir() and not any(shutil.which(cmd) for cmd in host.commands):
                continue
            detected.append(host.name)
            if shared_home:
                root = Path(shared_home).expanduser()
            elif host.shared:
                continue
            if not root.is_absolute():
                raise ValueError(f"expected an absolute path, got {root}")
            roots.append(root)
        except (ValueError, OSError, RuntimeError) as exc:
            emit.note(f"warning: skipping {host.name}: {exc}")

    # Resolve dotfiles-managed ancestors, never an untrusted skill itself.
    paths = []
    for root in roots:
        try:
            path = (root / "skills").resolve() / "unfoldx" / "SKILL.md"
            if path not in paths:
                paths.append(path)
        except (OSError, RuntimeError) as exc:
            emit.note(f"warning: skipping {root}: {exc}")
    return detected, paths


def _read(path: Path) -> bytes | None:
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("external skill link; manage it with its original installer")
    if not path.exists():
        return None
    if not path.is_file():
        raise ValueError("expected a regular file")
    return path.read_bytes()


# Exact published skills, not a version header that a local edit could retain.
_OFFICIAL = {
    "6d2ec9b9f784b0a7310d08071dc3101182c64297a7fc74e5fef138e266230cda",  # 0.11.6
    "563bb6efcbec649e66a626b79098eaa86ffc929510443ca0eaa841476d929aa7",  # 0.11.5
    "5c4e8cbca5160c668859a53552fcdfb33cc5c8551f5f1f7f963d78d575f8df00",
    "2e3081c449178809a8be4a5ce066506d9d455e11c743c2ac2da09bb654c486cf",  # 0.11.2
    "85ab112f4b956adbf9bf172aba6c4b739b6e2a02bc64dd2e47d6a6b0a8111754",  # 0.11.3
    "2e966e7b6ca19e7487efd5184c8bbd024a90cb675fe54bd2267bf217c2c520c5",
    "7dfa8eacc6e9eb8a9ae70a943be4ef043afd247ac98a4d470e56f3da9d125296",  # 0.11.4
}


def _action(previous: bytes | None, content: bytes) -> str:
    if previous is None:
        return "create"
    if previous == content:
        return "unchanged"
    if hashlib.sha256(previous.replace(b"\r\n", b"\n")).hexdigest() in _OFFICIAL:
        return "update"
    return "backup_and_update"


def _restore(backup: Path, path: Path) -> str:
    if os.name == "nt":
        src, dst = (str(p).replace("'", "''") for p in (backup, path))
        return f"Copy-Item -LiteralPath '{src}' -Destination '{dst}' -Force"
    return shlex.join(["cp", str(backup), str(path)])


def _write(path: Path, content: bytes, previous: bytes | None, row: dict, emit: Emitter) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Explicit creation mode lets the kernel apply umask without changing it
    # process-wide. Replacements inherit the old permissions before the rename.
    temp = path.with_name(f".SKILL.{secrets.token_hex(12)}")
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644 if previous is None else 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        current = _read(path)
        if current == content:
            row["action"] = "unchanged"
            return
        if current != previous:
            raise ValueError("skill changed during setup; rerun to review")
        if previous is not None:
            temp.chmod(stat.S_IMODE(path.stat().st_mode))
            if row["action"] == "backup_and_update":
                with tempfile.NamedTemporaryFile(dir=path.parent, prefix="SKILL.md.", suffix=".bak", delete=False) as f:
                    f.write(previous)
                backup = Path(f.name)
                row.update(backup=str(backup), restore=_restore(backup, path))
                emit.note(f"Restore: {row['restore']}")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _skills(targets: list[Path], dry_run: bool, emit: Emitter) -> list[dict]:
    content = Path(__file__).with_name("SKILL.md").read_bytes()
    actions = []
    for path in targets:
        row = {"path": str(path)}
        try:
            # npx skills may link a host to the shared installation.
            if path.parent.is_symlink() or path.is_symlink():
                linked = path.resolve()
                if linked != path and linked in targets:
                    continue
            old = _read(path)
            row["action"] = _action(old, content)
            if not dry_run and old != content:
                _write(path, content, old, row, emit)
        except (ValueError, RuntimeError, OSError) as exc:
            row.update(action="skipped", reason=str(exc))
            emit.note(f"warning: skipping {path}: {exc}")
        actions.append(row)
    return actions


# Extra seconds for the installed CLI to start before setup stops waiting for it.
_PROBE_GRACE_SEC = 10.0


# Only a missing or rejected credential warrants a new device code. Missing
# scopes, rate limits, timeouts and unknown auth codes surface unchanged.
_RELOGIN_CODES = frozenset({"not_logged_in", "credential_invalid", "credential_expired", "credential_revoked",
                            "http_401"})


def _needs_login(exc: UnfoldxError) -> bool:
    return exc.type == "auth_failed" and exc.code in _RELOGIN_CODES


def _installed_whoami(executable: str, settings: Settings) -> None:
    # uvx may not have the persistent tool's keyring extra. Ask the installed
    # CLI to verify its own credential without copying tokens between processes.
    command = [executable, "whoami", "--json", "--api-base", settings.api_base,
               "--timeout", str(settings.timeout_sec)]
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=settings.timeout_sec + _PROBE_GRACE_SEC)
    except subprocess.TimeoutExpired:
        raise UnfoldxError("timeout", f"{executable} whoami did not answer in time. Retry setup.",
                           code="installed_whoami_timeout", retryable=True) from None
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise UnfoldxError("environment", f"Cannot run {executable} whoami. Check the installation and retry setup.",
                           code="installed_whoami_failed") from exc
    try:
        response = json.loads(result.stdout)
    except ValueError:
        response = None
    if result.returncode == 0 and isinstance(response, dict) and response.get("ok") is True:
        return
    raise _relayed(response) or UnfoldxError(
        "environment", f"Cannot verify the login of {executable}. Run '{executable} whoami' to see why, then retry setup.",
        code="installed_whoami_failed")


def _relayed(response) -> UnfoldxError | None:
    """Rebuild the installed CLI's error envelope, keeping only well-formed fields."""
    error = response.get("error") if isinstance(response, dict) else None
    if not (isinstance(error, dict) and error.get("type") in ERROR_TYPE_EXIT_CODES):
        return None
    code, message = error.get("code"), error.get("message")
    code = code if isinstance(code, str) and code else None
    retry_after, outcome, details = error.get("retry_after_sec"), error.get("outcome"), error.get("details")
    valid_retry = isinstance(retry_after, (int, float)) and not isinstance(retry_after, bool) and retry_after >= 0
    # The type and code decide the exit; an empty message must not drop them.
    message = message if isinstance(message, str) and message else code or error["type"]
    return UnfoldxError(error["type"], message, code=code,
                        retryable=error.get("retryable") is True,
                        retry_after_sec=retry_after if valid_retry else None,
                        outcome=outcome if isinstance(outcome, str) else None,
                        details=details if isinstance(details, dict) else None)


def _installed_login(executable: str, settings: Settings, emit: Emitter, open_browser: bool) -> dict:
    # Older CLI versions print the approval prompt on stderr but do not open
    # the browser. Relay it live, keeping stdout reserved for setup's JSON.
    command = [executable, "login", "--json", "--api-base", settings.api_base,
               "--timeout", str(settings.timeout_sec)]
    try:
        with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as output:
            with subprocess.Popen(command, stdout=output, stderr=subprocess.PIPE, text=True) as proc:
                for line in proc.stderr:
                    emit.note(line.rstrip())
                    prompt = re.fullmatch(r"Open (https://\S+) and approve code \S+\.", line.strip())
                    if open_browser and prompt:
                        open_login_url(prompt[1])
                        open_browser = False
            output.seek(0)
            response = json.load(output)
    except (OSError, ValueError) as exc:
        raise UnfoldxError("environment", f"Cannot complete login with {executable}. Retry unfoldx login.",
                           code="installed_login_failed") from exc
    if proc.returncode or not isinstance(response, dict) or response.get("ok") is not True:
        # Relay the installed CLI's own error so agents can branch on it.
        raise _relayed(response) or UnfoldxError("auth_failed", "Installed CLI login failed. Retry unfoldx login.",
                                                 code="installed_login_failed")
    return {"logged_in": True, "reused": False}


def _authorize(settings: Settings, emit: Emitter, installation: Installation) -> dict:
    interactive = sys.stdin is not None and sys.stdin.isatty() and os.getenv("CI", "").lower() not in ("1", "true", "yes")
    env_token = os.getenv("UNFOLDX_TOKEN", "").strip()
    if not interactive and not env_token:
        emit.note("Device login skipped. Set UNFOLDX_TOKEN or run unfoldx login in a terminal.")
        return {"skipped": True}
    headless = sys.platform.startswith("linux") and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY"))
    open_browser = not headless and not os.getenv("SSH_CONNECTION")
    if installation.executable and not env_token:
        try:
            _installed_whoami(installation.executable, settings)
            return {"logged_in": True, "reused": True}
        except UnfoldxError as exc:
            if not _needs_login(exc):
                raise
        return _installed_login(installation.executable, settings, emit, open_browser)
    token = load_token(settings.api_base)
    if token:
        try:
            ApiClient(settings.api_base, token, settings.timeout_sec, client="cli").get("/v2/me")
            return {"logged_in": True, "reused": True}
        except UnfoldxError as exc:
            if not _needs_login(exc) or os.environ.get("UNFOLDX_TOKEN"):
                raise
    return device_login(None, settings, emit, open_browser=open_browser)


def cmd_setup(args, settings: Settings, emit: Emitter) -> int:
    hosts, targets = _targets(Path.home(), emit)
    installation = Installation("preview") if args.dry_run else install_cli(emit)
    actions = _skills(targets, args.dry_run, emit)
    if not any(row["action"] in {"create", "update", "backup_and_update", "unchanged"} for row in actions):
        raise UnfoldxError("environment", "No usable Skill destination. Check the warnings and retry setup.",
                           code="no_skill_target", details={"skills": actions, "cli_status": installation.status})
    authorization = {"skipped": True}
    if not args.no_login and not args.dry_run:
        authorization = _authorize(settings, emit, installation)
    emit.result({"dry_run": args.dry_run, "cli": f"unfoldx>={__version__}", "cli_status": installation.status,
                 "upgrade_hint": installation.upgrade_hint, "hosts": hosts, "skills": actions, "authorization": authorization})
    return EXIT_OK
