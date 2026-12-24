"""Bundle src/learntour into one file that Python can run: python tools/build_pyz.py [OUTPUT]

The default output is build/learntour.pyz. Uses only the standard library.
"""
import sys
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build(target):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    zipapp.create_archive(ROOT / "src", target, interpreter="/usr/bin/env python3", main="learntour:_entry",
                          filter=lambda path: path.parts[0] == "learntour" and path.suffix == ".py")
    return target


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else ROOT / "build" / "learntour.pyz"))
