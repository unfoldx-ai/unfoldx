"""Minimal offline wheel index for exercising the real uv tool manager."""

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
