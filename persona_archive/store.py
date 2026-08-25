"""Append-only evidence store with traceable persona claims.

The store is the single source of truth for the persona archive. Evidence is
append-only; claims (generated persona conclusions) live in separate tables
with citations back to evidence, so every conclusion can be audited.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 2

LAYERS = ("基础信息", "生活结构", "人物性情", "场景表达")
CLAIM_STATUSES = ("pending", "confirmed", "rejected")


@dataclass(frozen=True)
class Evidence:
    """One piece of raw evidence about a person."""

    id: int
    person: str
    ts: str
    source: str
    text: str
    note: str
    media_path: str | None


@dataclass(frozen=True)
class Claim:
    """One traceable persona conclusion.

    evidence_ids are the raw evidence rows this claim is grounded in.
    """

    id: int
    person: str
    layer: str
    content: str
    confidence: float
    status: str
    generation: int
    created_at: str
    evidence_ids: tuple[int, ...]


class EvidenceStore:
    """SQLite-backed persona archive (evidence + claims).

    Args:
        path: Path to the SQLite database file.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def _migrate(self) -> None:
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            self._conn.execute(
                """
                CREATE TABLE evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person TEXT NOT NULL,
                    ts TEXT NOT NULL,
                    source TEXT NOT NULL,
                    text TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    media_path TEXT
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX idx_evidence_person_ts ON evidence(person, ts)"
            )
        if version < 2:
            self._conn.execute(
                """
                CREATE TABLE claim (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person TEXT NOT NULL,
                    layer TEXT NOT NULL,
                    content TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    generation INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE claim_evidence (
                    claim_id INTEGER NOT NULL REFERENCES claim(id) ON DELETE CASCADE,
                    evidence_id INTEGER NOT NULL REFERENCES evidence(id),
                    PRIMARY KEY (claim_id, evidence_id)
                )
                """
            )
        if version != SCHEMA_VERSION:
            self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> EvidenceStore:
        return self

    def __exit__(self, *exc: object) -> bool:
        self.close()
        return False

    # --- evidence ---

    def add(
        self,
        person: str,
        text: str,
        source: str = "manual",
        note: str = "",
        ts: str | None = None,
        media_path: str | None = None,
    ) -> Evidence:
        """Append one piece of evidence and return it.

        Args:
            person: Who the evidence is about.
            text: The raw content.
            source: Channel the content came from (e.g. 朋友圈 / 聊天 / 博主).
            note: Optional note from the person recording it.
            ts: Optional ISO-8601 timestamp; defaults to now (UTC).
            media_path: Optional path to an attached image or file.

        Returns:
            The inserted Evidence row.
        """
        if not person.strip() or not text.strip():
            raise ValueError("person and text must be non-empty")
        ts = ts or datetime.now(timezone.utc).isoformat()
        cur = self._conn.execute(
            "INSERT INTO evidence (person, ts, source, text, note, media_path) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (person.strip(), ts, source, text.strip(), note, media_path),
        )
        self._conn.commit()
        return self.get(cur.lastrowid)

    def get(self, evidence_id: int) -> Evidence | None:
        row = self._conn.execute(
            "SELECT * FROM evidence WHERE id = ?", (evidence_id,)
        ).fetchone()
        return Evidence(**dict(row)) if row else None

    def timeline(self, person: str | None = None, limit: int = 100) -> list[Evidence]:
        """Return evidence newest-first.

        Args:
            person: Filter by person; None returns everyone.
            limit: Maximum number of rows.
        """
        if person:
            rows = self._conn.execute(
                "SELECT * FROM evidence WHERE person = ? "
                "ORDER BY ts DESC, id DESC LIMIT ?",
                (person, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM evidence ORDER BY ts DESC, id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [Evidence(**dict(r)) for r in rows]

    def persons(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT DISTINCT person FROM evidence ORDER BY person"
        ).fetchall()
        return [r["person"] for r in rows]

    def count(self, person: str | None = None) -> int:
        if person:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM evidence WHERE person = ?", (person,)
            ).fetchone()
        else:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM evidence").fetchone()
        return row["n"]

    def evidence_ids(self, person: str) -> list[int]:
        """Return every evidence id for a person, in insertion order."""
        rows = self._conn.execute(
            "SELECT id FROM evidence WHERE person = ? ORDER BY id", (person,)
        ).fetchall()
        return [r["id"] for r in rows]

    # --- claims ---

    def add_claim(
        self,
        person: str,
        layer: str,
        content: str,
        confidence: float,
        evidence_ids: list[int],
        status: str = "pending",
        generation: int = 1,
    ) -> Claim:
        """Insert one claim linked to its supporting evidence.

        Args:
            person: Who the claim is about.
            layer: One of LAYERS.
            content: The claim text.
            confidence: Float in [0, 1].
            evidence_ids: Evidence ids this claim is grounded in. Only ids that
                exist and belong to the same person are linked.
            status: pending | confirmed | rejected.
            generation: Generation number for this person+layer.

        Returns:
            The inserted Claim row.
        """
        if layer not in LAYERS:
            raise ValueError(f"layer must be one of {LAYERS}")
        if status not in CLAIM_STATUSES:
            raise ValueError(f"status must be one of {CLAIM_STATUSES}")
        confidence = max(0.0, min(1.0, float(confidence)))
        created_at = datetime.now(timezone.utc).isoformat()
        cur = self._conn.execute(
            "INSERT INTO claim (person, layer, content, confidence, status, "
            "generation, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (person, layer, content, confidence, status, generation, created_at),
        )
        claim_id = cur.lastrowid
        for eid in evidence_ids:
            row = self._conn.execute(
                "SELECT id FROM evidence WHERE id = ? AND person = ?", (eid, person)
            ).fetchone()
            if row:
                self._conn.execute(
                    "INSERT OR IGNORE INTO claim_evidence (claim_id, evidence_id) "
                    "VALUES (?, ?)",
                    (claim_id, eid),
                )
        self._conn.commit()
        return self.get_claim(claim_id)

    def _claim_from_row(self, row: sqlite3.Row) -> Claim:
        evs = self._conn.execute(
            "SELECT evidence_id FROM claim_evidence WHERE claim_id = ? ORDER BY evidence_id",
            (row["id"],),
        ).fetchall()
        return Claim(
            id=row["id"],
            person=row["person"],
            layer=row["layer"],
            content=row["content"],
            confidence=row["confidence"],
            status=row["status"],
            generation=row["generation"],
            created_at=row["created_at"],
            evidence_ids=tuple(r["evidence_id"] for r in evs),
        )

    def get_claim(self, claim_id: int) -> Claim | None:
        row = self._conn.execute(
            "SELECT * FROM claim WHERE id = ?", (claim_id,)
        ).fetchone()
        return self._claim_from_row(row) if row else None

    def latest_generation(self, person: str, layer: str) -> int:
        row = self._conn.execute(
            "SELECT MAX(generation) AS g FROM claim WHERE person = ? AND layer = ?",
            (person, layer),
        ).fetchone()
        return row["g"] or 0

    def active_claims(self, person: str, layer: str | None = None) -> list[Claim]:
        """Return current claims: latest generation per layer, not rejected."""
        layers = [layer] if layer else list(LAYERS)
        out: list[Claim] = []
        for l in layers:
            gen = self.latest_generation(person, l)
            if gen == 0:
                continue
            rows = self._conn.execute(
                "SELECT * FROM claim WHERE person = ? AND layer = ? AND generation = ? "
                "AND status != 'rejected' ORDER BY id",
                (person, l, gen),
            ).fetchall()
            out.extend(self._claim_from_row(r) for r in rows)
        return out

    def all_claims(self, person: str | None = None) -> list[Claim]:
        if person:
            rows = self._conn.execute(
                "SELECT * FROM claim WHERE person = ? ORDER BY id", (person,)
            ).fetchall()
        else:
            rows = self._conn.execute("SELECT * FROM claim ORDER BY id").fetchall()
        return [self._claim_from_row(r) for r in rows]

    def set_claim_status(self, claim_id: int, status: str) -> Claim:
        if status not in CLAIM_STATUSES:
            raise ValueError(f"status must be one of {CLAIM_STATUSES}")
        self._conn.execute(
            "UPDATE claim SET status = ? WHERE id = ?", (status, claim_id)
        )
        self._conn.commit()
        return self.get_claim(claim_id)
