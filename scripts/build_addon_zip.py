#!/usr/bin/env python3
"""Package openui_blender into a 1-click installable Blender Add-on / Extension .zip."""

from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent.parent
SRC_PKG = ROOT / "openui_blender"
DIST_DIR = ROOT / "dist"


def build_zip() -> Path:
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    out_zip = DIST_DIR / "openui_blender.zip"

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(SRC_PKG.rglob("*")):
            if path.is_dir() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            arcname = Path("openui_blender") / path.relative_to(SRC_PKG)
            zf.write(path, arcname.as_posix())

    print(f"Built Blender add-on archive: {out_zip} ({out_zip.stat().st_size:,} bytes)")
    return out_zip


if __name__ == "__main__":
    build_zip()
