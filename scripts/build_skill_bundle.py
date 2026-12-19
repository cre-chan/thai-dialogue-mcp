"""Build the personal-use ZIP. No runtime dependencies, models or credentials are bundled."""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "skills/language-drill"
OUTPUT = BUNDLE / "download/language-drill-skills.zip"
RESOURCES = {
    "language-drill-practice": ["drill.md"],
    "language-drill-setup": ["setup.md", "operations.md"],
    "language-drill-manage-connection": ["setup.md", "operations.md"],
}


def build_skills(source: Path) -> dict[str, dict[str, bytes]]:
    """Bundle shared resources inside each skill so it can be loaded independently."""
    skills = {}
    for name, references in RESOURCES.items():
        paths = {"SKILL.md": source / name / "SKILL.md"}
        paths.update({f"references/{ref}": source / "references" / ref for ref in references})
        if name != "language-drill-practice":
            for script in (
                "check_mcp.py",
                "configure_tunnel.py",
                "safe_diagnostics.py",
                "stdio_command.py",
                "prepare_key_file.py",
            ):
                paths[f"scripts/{script}"] = source / "scripts" / script
        for path in paths.values():
            if path.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
                raise ValueError("SKILL外の参照・シンボリックリンクはコピーしません。")
        files = {relative: path.read_bytes() for relative, path in paths.items()}
        files["SKILL.md"] = files["SKILL.md"].replace(b"(../references/", b"(references/")
        skills[name] = files
    return skills


def build(output: Path = OUTPUT) -> Path:
    files = {}
    for name, resources in build_skills(BUNDLE).items():
        for relative, content in resources.items():
            files[f"language-drill-skills/{name}/{relative}"] = content
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    return output


if __name__ == "__main__":
    print(build())
