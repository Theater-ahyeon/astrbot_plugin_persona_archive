"""Copy the vendored core from the sibling dev repo, if present.

The plugin vendors the core under ./persona_archive so it stays self-contained.
When you change the core in the sibling repo, run this to re-sync:

    python sync_core.py ../persona-archive/persona_archive
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

DEFAULT = Path(__file__).resolve().parent.parent / "persona-archive" / "persona_archive"
CORE_FILES = ("__init__.py", "store.py", "engine.py")


def main(argv: list[str]) -> int:
    src = Path(argv[1]) if len(argv) > 1 else DEFAULT
    if not (src / "store.py").exists():
        print(f"source not found: {src}")
        return 1
    dst = Path(__file__).resolve().parent / "persona_archive"
    dst.mkdir(exist_ok=True)
    for name in CORE_FILES:
        shutil.copyfile(src / name, dst / name)
    print(f"synced core from {src}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
