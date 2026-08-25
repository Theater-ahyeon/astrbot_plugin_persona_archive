"""Deterministic archive operations for the persona-archive Skill.

Run by the AstrBot agent through its Python/shell tool. This script only reads
and writes local data; the agent performs the actual reasoning. Local testing
can override the data locations with PERSONA_ARCHIVE_DATA_DIR and
PERSONA_ARCHIVE_DB.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _plugin_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _data_dir() -> Path:
    env = os.environ.get("PERSONA_ARCHIVE_DATA_DIR")
    if env:
        return Path(env)
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_data_path
        return Path(get_astrbot_data_path()) / "persona_archive"
    except Exception:
        return Path.home() / ".astrbot" / "data" / "persona_archive"


def _db_path() -> Path:
    env = os.environ.get("PERSONA_ARCHIVE_DB")
    return Path(env) if env else _data_dir() / "evidence.db"


def _target_path() -> Path:
    return _data_dir() / "target.json"


def _import_store():
    sys.path.insert(0, str(_plugin_root()))
    from persona_archive.store import EvidenceStore
    return EvidenceStore


def _current_target() -> str:
    path = _target_path()
    if path.exists():
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(value, str) and value.strip():
                return value.strip()
        except Exception:
            pass
    return "她"


def cmd_get_target(args: argparse.Namespace) -> int:
    print(_current_target())
    return 0


def cmd_set_target(args: argparse.Namespace) -> int:
    path = _target_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(args.name, ensure_ascii=False), encoding="utf-8")
    print(f"分析对象已设为：{args.name}")
    return 0


def cmd_remember(args: argparse.Namespace) -> int:
    store_cls = _import_store()
    with store_cls(_db_path()) as s:
        ev = s.add(
            args.person or _current_target(),
            args.content,
            source=args.source,
            note=args.note or "",
        )
    print(f"已记 #{ev.id}（来源：{ev.source}）")
    return 0


def cmd_evidence(args: argparse.Namespace) -> int:
    store_cls = _import_store()
    person = args.person or _current_target()
    with store_cls(_db_path()) as s:
        rows = s.timeline(person, limit=args.limit)
    print(f"分析对象：{person}")
    if not rows:
        print("（暂无证据）")
        return 0
    for ev in reversed(rows):
        note = f" | 备注：{ev.note}" if ev.note else ""
        print(f"#{ev.id} [{ev.ts}] ({ev.source}) {ev.text}{note}")
    return 0


def cmd_claims(args: argparse.Namespace) -> int:
    store_cls = _import_store()
    person = args.person or _current_target()
    with store_cls(_db_path()) as s:
        claims = s.active_claims(person)
    if not claims:
        print("（暂无画像结论，可基于证据直接归纳）")
        return 0
    for c in claims:
        refs = ",".join(str(x) for x in c.evidence_ids)
        print(f"[{c.layer}] {c.content}（置信度{c.confidence:.2f}，证据[{refs}]）")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="archive.py", description="Persona archive data ops.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("get-target")
    p.set_defaults(func=cmd_get_target)

    p = sub.add_parser("set-target")
    p.add_argument("name")
    p.set_defaults(func=cmd_set_target)

    p = sub.add_parser("remember")
    p.add_argument("content")
    p.add_argument("source")
    p.add_argument("--person", default=None)
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_remember)

    p = sub.add_parser("evidence")
    p.add_argument("--person", default=None)
    p.add_argument("--limit", type=int, default=100)
    p.set_defaults(func=cmd_evidence)

    p = sub.add_parser("claims")
    p.add_argument("--person", default=None)
    p.set_defaults(func=cmd_claims)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
