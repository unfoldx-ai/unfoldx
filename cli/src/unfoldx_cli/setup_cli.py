"""Resolve the persistent CLI behind a potentially temporary uvx launcher."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .output import Emitter


@dataclass(frozen=True)
class Installation:
    status: str
    executable: str | None = None
    upgrade_hint: str | None = None


def _managed_cli(uv: str) -> tuple[str, str] | None:
    listing = subprocess.run([uv, "tool", "list", "--show-paths", "--color", "never"],
                             capture_output=True, text=True, check=True, timeout=15)
    owner = None
    for line in listing.stdout.splitlines():
        if not line.startswith("- "):
            owner = line.partition(" ")[0]
        elif owner and (entry := re.fullmatch(r"- unfoldx(?:\.exe)? \((.+)\)", line)):
            return owner, entry[1]
    return None


def _persistent_cli() -> str | None:
    # uvx prepends its environment to PATH. Counting that copy as installed
    # would leave a new user without a CLI after the installer exits.
    scripts = Path(sys.prefix) / ("Scripts" if os.name == "nt" else "bin")
    search = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p and (sys.prefix == sys.base_prefix or Path(p) != scripts)]
    return shutil.which("unfoldx", path=os.pathsep.join(search)) if search else None


def _version(executable: str) -> tuple[int, ...] | None:
    try:
        # Avoid creating stale bytecode just before an in-place upgrade.
        result = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=5,
                                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    version = re.fullmatch(r"unfoldx (\d+\.\d+\.\d+)", result.stdout.strip())
    return tuple(map(int, version[1].split("."))) if result.returncode == 0 and version else None


def _status(executable: str, emit: Emitter | None = None) -> str:
    """current, outdated, or unknown when --version gave no answer; only outdated earns an upgrade hint."""
    version = _version(executable)
    if version is None:
        if emit:
            emit.note(f"warning: version probe failed for {executable}. Check it with: {executable} --version")
        return "unknown"
    return "current" if version >= tuple(map(int, __version__.split("."))) else "outdated"


def _current(executable: str) -> bool:
    return _status(executable) == "current"


def _version_hint(command: str) -> str:
    return f"CLI version mismatch (need unfoldx >= {__version__}). Upgrade with: {command}"


def _tool_entry() -> str | None:
    uv = shutil.which("uv")
    try:
        managed = _managed_cli(uv) if uv else None
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    return managed[1] if managed else None


def _same_file(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return Path(a).resolve() == Path(b).resolve()


def _warn_if_shadowed(on_path: str, entry: str, emit: Emitter) -> None:
    # An older copy earlier on PATH (pip, pipx, a package manager) keeps
    # running instead of the CLI that uv just installed or verified.
    if _same_file(on_path, entry):
        return
    old, new = _version(on_path), _version(entry)
    if old is None and new is not None:
        emit.note(f"warning: {on_path} runs before {entry} on PATH, and its version is unknown. "
                  f"Check it with: {on_path} --version")
        return
    if old is None or new is None or old >= new:
        return
    show = lambda v: ".".join(map(str, v))  # noqa: E731
    emit.note(f"warning: PATH runs unfoldx {show(old)} at {on_path} before unfoldx {show(new)} at {entry}. "
              f"Move {Path(entry).parent} ahead of {Path(on_path).parent} in PATH, or remove the older copy, "
              "then restart your shell.")


def install_cli(emit: Emitter) -> Installation:
    installation = _install_cli(emit)
    on_path = _persistent_cli()
    if not on_path:
        if installation.executable or installation.status == "installed":
            emit.note("warning: unfoldx is not on PATH. Run uv tool update-shell and restart your shell.")
        return installation
    entry = installation.executable or (_tool_entry() if installation.status == "installed" else None)
    if entry:
        _warn_if_shadowed(on_path, entry, emit)
    return installation


def _install_cli(emit: Emitter) -> Installation:
    uv = shutil.which("uv")
    requirement = f"unfoldx>={__version__}"
    action = "install"
    managed = None
    existing = _persistent_cli()
    try:
        managed = _managed_cli(uv) if uv else None
        if managed and managed[0] == "unfoldx-mcp":
            emit.note("Using the CLI provided by unfoldx-mcp. Upgrade with: uv tool upgrade unfoldx-mcp")
            hint = (_version_hint("uv tool upgrade unfoldx-mcp")
                    if _status(managed[1], emit) == "outdated" else None)
            return Installation("provided by unfoldx-mcp", managed[1], hint)
        if existing and _current(existing):
            return Installation("already installed", existing)
        if managed:
            owner, executable = managed
            if owner != "unfoldx":
                emit.note(f"warning: CLI owned by {owner}. Run the latest with: uvx unfoldx@latest --version")
                return Installation("other provider", executable)
            if existing != executable and _current(executable):
                return Installation("already installed", executable)
            # Upgrade reuses the original requirements, including extras and
            # --with packages. Never replace a pinned tool on resolution failure.
            action = "upgrade"
        if uv:
            subprocess.run([uv, "tool", action, requirement], capture_output=True, check=True)
            return Installation("upgraded" if managed else "installed", managed[1] if managed else None)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        pass
    if managed:
        emit.note(f'warning: kept existing {managed[0]} tool. Review its version pin before retrying '
                  f'uv tool upgrade "{requirement}". Run the latest with: uvx unfoldx@latest whoami')
        hint = (_version_hint(f'uv tool upgrade "{requirement}" (check the existing pin)')
                if _status(managed[1], emit) == "outdated" else None)
        return Installation("warning: existing tool retained", managed[1], hint)
    emit.note("warning: CLI setup incomplete. Check ownership and pins with 'uv tool list --show-paths', "
              f"then retry 'uv tool {action} \"{requirement}\"'. For pipx use 'pipx upgrade unfoldx', "
              "for pip use 'python -m pip install --user -U unfoldx'. Fallback: uvx unfoldx@latest whoami")
    hint = (_version_hint("pipx upgrade unfoldx or python -m pip install --user -U unfoldx")
            if existing and _status(existing, emit) == "outdated" else None)
    return Installation("warning: check installation", existing, hint)
