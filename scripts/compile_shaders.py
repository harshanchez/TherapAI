"""Compile the desktop app's shaders after changing a .frag file.

Run with: uv run python scripts/compile_shaders.py
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

SHADERS = Path(__file__).parents[1] / "src/therapai/desktop/qml/shaders"


def main() -> None:
    compiler = shutil.which("pyside6-qsb")
    if compiler is None:
        raise SystemExit("pyside6-qsb was not found. Run this through uv.")
    for source in sorted(SHADERS.glob("*.frag")):
        target = source.with_name(source.name + ".qsb")
        subprocess.run(
            [compiler, "--glsl", "100 es,120,150", "--hlsl", "50", "--msl", "12",
             "-o", str(target), str(source)],
            check=True,
        )
        print(f"{target.name}: {target.stat().st_size} bytes")


if __name__ == "__main__":
    main()
