"""Minimal offline wheel index for exercising the real uv tool manager."""

from pathlib import Path
from zipfile import ZipFile

from unfoldx_cli import __version__


def wheel(index, name, version, requires=""):
    package = name.replace("-", "_")
    prefix = f"{package}-{version}"
    info = prefix + ".dist-info"
    files = {
        f"{info}/METADATA": f"Metadata-Version: 2.3\nName: {name}\nVersion: {version}\n{requires}",
        f"{info}/WHEEL": "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        f"{package}.py": f"def main(): print('{name} {version}')\n",
    }
    if name == "unfoldx":
        # Exercise the actual installed login command in a separate interpreter.
        source = Path(__file__).resolve().parents[1] / "src/unfoldx_cli"
        for module in source.glob("*.py"):
            files[f"unfoldx_cli/{module.name}"] = module.read_bytes()
        files["unfoldx_cli/openapi.json"] = (source / "openapi.json").read_bytes()
        files["unfoldx.py"] = f"""
import sys
def main():
    if sys.argv[1:] == ["--version"]:
        print("unfoldx {version}")
    else:
        from unfoldx_cli.main import cli
        cli()
"""
    if name == "keyring":
        files["keyring.py"] = """
from pathlib import Path
store = Path.home() / "test-keyring"
def get_password(service, user):
    return store.read_text() if store.exists() else None
def set_password(service, user, value):
    store.write_text(value)
"""
    if name != "keyring":
        files[f"{info}/entry_points.txt"] = f"[console_scripts]\n{name} = {package}:main\n"
    with ZipFile(index / f"{prefix}-py3-none-any.whl", "w") as archive:
        for path, content in files.items():
            archive.writestr(path, content)
        record = f"{info}/RECORD"
        archive.writestr(record, "".join(f"{path},,\n" for path in [*files, record]))


def make_index(index):
    index.mkdir()
    for version in ("0.11.4", __version__):
        wheel(index, "unfoldx", version, 'Provides-Extra: keychain\nRequires-Dist: keyring; extra == "keychain"\n')
    wheel(index, "unfoldx-mcp", "0.11.4", "Requires-Dist: unfoldx==0.11.4\n")
    wheel(index, "keyring", "25.0")
