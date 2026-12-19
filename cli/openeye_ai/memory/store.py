"""SQLite-backed observation memory store with semantic recall.

Observations live in ``~/.openeye/memory/observations.db`` (stdlib
``sqlite3``). A legacy ``observations.jsonl`` next to it is imported once, on
first use; the JSONL file is left untouched.

Two recall paths:

* :meth:`ObservationMemoryStore.recall` — the original keyword + time-window +
  significance filter (unchanged semantics; used by ``/agent/recall`` and MCP).
* :meth:`ObservationMemoryStore.search` / :meth:`ask` — embedding search with
  cosine similarity (numpy, or ``sqlite-vec`` when installed), optional label
  and time filters, and question parsing for "when was the red mug last seen?".
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from openeye_ai.config import OPENEYE_HOME
from openeye_ai.schema import Observation, RecallQuery, RecallResult

logger = logging.getLogger(__name__)

DEFAULT_MEMORY_DIR = OPENEYE_HOME / "memory"  # import-time value; see _default_db_path
DEFAULT_MEMORY_PATH = DEFAULT_MEMORY_DIR / "observations.db"
LEGACY_JSONL_NAME = "observations.jsonl"


def _default_db_path() -> Path:
    """``<OPENEYE_HOME>/memory/observations.db``, read at call time.

    ``OPENEYE_MEMORY_DB`` overrides the full path.
    """
    import os

    from openeye_ai import config

    env = os.environ.get("OPENEYE_MEMORY_DB", "").strip()
    if env:
        return Path(env)
    return Path(config.OPENEYE_HOME) / "memory" / "observations.db"


_TIME_RANGES = {
    "last_5m": timedelta(minutes=5),
    "last_15m": timedelta(minutes=15),
    "last_1h": timedelta(hours=1),
    "last_6h": timedelta(hours=6),
    "last_24h": timedelta(hours=24),
    "last_7d": timedelta(days=7),
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT UNIQUE NOT NULL,
    tick INTEGER NOT NULL,
    ts TEXT NOT NULL,
    ts_epoch REAL NOT NULL,
    scene_summary TEXT NOT NULL DEFAULT '',
    change_description TEXT NOT NULL DEFAULT '',
    significance REAL NOT NULL DEFAULT 0,
    tags TEXT NOT NULL DEFAULT '[]',
    data TEXT NOT NULL,
    embedder TEXT,
    embedding BLOB
);
CREATE INDEX IF NOT EXISTS idx_obs_ts ON observations(ts_epoch);
CREATE TABLE IF NOT EXISTS observation_labels (
    obs_id TEXT NOT NULL,
    label TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0,
    ts_epoch REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_labels_label ON observation_labels(label, ts_epoch);
CREATE INDEX IF NOT EXISTS idx_labels_obs ON observation_labels(obs_id);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def _parse_ts(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def observation_text(obs: Observation) -> str:
    """Text used for embedding an observation."""
    labels = " ".join(sorted({d.label for d in obs.detections}))
    return " | ".join(
        p
        for p in (obs.scene_summary, obs.change_description, " ".join(obs.tags), labels)
        if p
    )


@dataclass
class MemoryHit:
    observation: Observation
    score: float

    def to_dict(self) -> dict:
        return {"score": round(self.score, 4), **self.observation.model_dump()}


@dataclass
class MemoryAnswer:
    question: str
    answer: str
    intent: str
    labels: list[str] = field(default_factory=list)
    last_seen: str | None = None
    hits: list[MemoryHit] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "answer": self.answer,
            "intent": self.intent,
            "labels": self.labels,
            "last_seen": self.last_seen,
            "hits": [h.to_dict() for h in self.hits],
        }


class ObservationMemoryStore:
    """SQLite store for agent observations.

    ``path`` may point at a ``.db`` file, or (for backwards compatibility) at a
    ``.jsonl`` file — the database is then the sibling ``.db`` and that JSONL
    file is migrated into it.
    """

    def __init__(self, path: str | Path | None = None, embedder=None) -> None:
        # No explicit path: resolve ~/.openeye lazily (at first use) from
        # openeye_ai.config.OPENEYE_HOME, so a test or OPENEYE_HOME override
        # set after import is honoured and module-level stores never touch
        # the real home directory at import time.
        self._explicit = path is not None
        self._set_paths(Path(path) if path is not None else _default_db_path())
        self._embedder = embedder
        self._conn: sqlite3.Connection | None = None
        self._lock = threading.RLock()
        self._vec_enabled: bool | None = None

    def _set_paths(self, p: Path) -> None:
        if p.suffix == ".jsonl":
            self.legacy_path: Path | None = p
            p = p.with_suffix(".db")
        else:
            self.legacy_path = p.with_name(LEGACY_JSONL_NAME)
        self.path = p

    # ── connection / migration ─────────────────────────────────────

    def _db(self) -> sqlite3.Connection:
        if not self._explicit:
            current = _default_db_path()
            if current != self.path:
                if self._conn is not None:
                    self._conn.close()
                    self._conn = None
                self._vec_enabled = None
                self._set_paths(current)
        if self._conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.path), check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)
            self._conn = conn
            self._migrate_jsonl()
        return self._conn

    def _migrate_jsonl(self) -> None:
        """Import a legacy observations.jsonl once.

        Non-destructive: the JSONL file is never moved or deleted. The import
        runs in one transaction and is committed (and marked done in ``meta``)
        only after the rows are verified in the database.
        """
        legacy = self.legacy_path
        if legacy is None or not legacy.exists():
            return
        conn = self._conn
        assert conn is not None
        key = f"migrated:{legacy.name}"
        if conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone():
            return
        ids: list[str] = []
        try:
            for line in legacy.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    obs = Observation.model_validate_json(line)
                except Exception as e:  # skip corrupt lines, keep the rest
                    logger.warning("Skipping unreadable memory line: %s", e)
                    continue
                self._insert(obs, embed=False)
                ids.append(obs.id)
            found = 0
            for i in range(0, len(ids), 500):
                chunk = ids[i : i + 500]
                ph = ",".join("?" for _ in chunk)
                found += conn.execute(
                    f"SELECT COUNT(*) FROM observations WHERE id IN ({ph})", chunk
                ).fetchone()[0]
            if found != len(set(ids)):
                raise RuntimeError(f"verified {found} of {len(set(ids))} rows")
            conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)",
                (key, str(len(ids))),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            logger.exception(
                "Memory migration from %s failed; JSONL left as is", legacy
            )
            return
        logger.info("Imported %d observations from %s (file kept)", len(ids), legacy)

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    @property
    def embedder(self):
        if self._embedder is None:
            from openeye_ai.memory.embeddings import get_embedder

            self._embedder = get_embedder()
        return self._embedder

    # ── writes ─────────────────────────────────────────────────────

    def _insert(self, observation: Observation, embed: bool = True) -> None:
        conn = self._conn
        assert conn is not None
        ts = _parse_ts(observation.timestamp).timestamp()
        emb_name, emb_blob = None, None
        if embed:
            try:
                vec = self.embedder.embed([observation_text(observation)])[0]
                emb_name, emb_blob = (
                    self.embedder.name,
                    vec.astype(np.float32).tobytes(),
                )
            except Exception as e:  # embedding is best-effort; recall re-embeds
                logger.warning("Embedding failed: %s", e)
        conn.execute(
            "INSERT OR REPLACE INTO observations(id, tick, ts, ts_epoch, "
            "scene_summary, change_description, significance, tags, data, "
            "embedder, embedding) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                observation.id,
                observation.tick,
                observation.timestamp,
                ts,
                observation.scene_summary,
                observation.change_description,
                observation.significance,
                json.dumps(observation.tags),
                observation.model_dump_json(),
                emb_name,
                emb_blob,
            ),
        )
        conn.execute(
            "DELETE FROM observation_labels WHERE obs_id = ?", (observation.id,)
        )
        best: dict[str, float] = {}
        for d in observation.detections:
            key = d.label.lower()
            best[key] = max(best.get(key, 0.0), d.confidence)
        conn.executemany(
            "INSERT INTO observation_labels(obs_id, label, confidence, ts_epoch) "
            "VALUES (?,?,?,?)",
            [(observation.id, lb, c, ts) for lb, c in best.items()],
        )

    def store(self, observation: Observation) -> None:
        """Persist an observation (and its embedding)."""
        with self._lock:
            self._db()
            self._insert(observation)
            self._conn.commit()

    # ── reads ──────────────────────────────────────────────────────

    @staticmethod
    def _row_obs(row: sqlite3.Row) -> Observation:
        return Observation.model_validate_json(row["data"])

    def _load_all(self) -> list[Observation]:
        with self._lock:
            rows = (
                self._db()
                .execute("SELECT data FROM observations ORDER BY seq")
                .fetchall()
            )
        return [self._row_obs(r) for r in rows]

    def count(self) -> int:
        with self._lock:
            return self._db().execute("SELECT COUNT(*) FROM observations").fetchone()[0]

    def known_labels(self) -> list[str]:
        with self._lock:
            rows = (
                self._db()
                .execute("SELECT DISTINCT label FROM observation_labels")
                .fetchall()
            )
        return [r[0] for r in rows]

    def recall(self, query: RecallQuery) -> RecallResult:
        """Filter observations by time range, significance, and keyword."""
        sql = "SELECT data FROM observations WHERE 1=1"
        params: list = []
        if query.time_range and query.time_range in _TIME_RANGES:
            cutoff = datetime.now(timezone.utc) - _TIME_RANGES[query.time_range]
            sql += " AND ts_epoch >= ?"
            params.append(cutoff.timestamp())
        if query.significance_min > 0:
            sql += " AND significance >= ?"
            params.append(query.significance_min)
        sql += " ORDER BY ts_epoch DESC, seq DESC"
        with self._lock:
            rows = self._db().execute(sql, params).fetchall()
        # Keyword match in Python (unicode-aware lower(), same text as before).
        obs = [self._row_obs(r) for r in rows]
        if query.query:
            keywords = query.query.lower().split()
            obs = [
                o
                for o in obs
                if any(
                    kw
                    in f"{o.scene_summary} {o.change_description} {' '.join(o.tags)}".lower()
                    for kw in keywords
                )
            ]
        total = len(obs)
        return RecallResult(
            observations=obs[: query.limit], query=query.query, total_matches=total
        )

    def recall_recent(self, n: int = 5) -> list[Observation]:
        """Return the last N observations, oldest first."""
        with self._lock:
            rows = (
                self._db()
                .execute(
                    "SELECT data FROM observations ORDER BY seq DESC LIMIT ?", (n,)
                )
                .fetchall()
            )
        return [self._row_obs(r) for r in reversed(rows)]

    # ── semantic search ────────────────────────────────────────────

    def _try_vec(self) -> bool:
        """Load sqlite-vec if installed; cosine search then runs in SQL."""
        if self._vec_enabled is None:
            self._vec_enabled = False
            try:
                import sqlite_vec  # type: ignore

                conn = self._db()
                conn.enable_load_extension(True)
                sqlite_vec.load(conn)
                conn.enable_load_extension(False)
                self._vec_enabled = True
            except Exception:
                pass
        return self._vec_enabled

    def _reembed_stale(self, ids: list[str] | None = None) -> None:
        """Embed rows that have no embedding or one from another embedder."""
        name = self.embedder.name
        sql = "SELECT id, data FROM observations WHERE (embedder IS NULL OR embedder != ?)"
        params: list = [name]
        rows = self._db().execute(sql, params).fetchall()
        if ids is not None:
            wanted = set(ids)
            rows = [r for r in rows if r["id"] in wanted]
        if not rows:
            return
        texts = [observation_text(self._row_obs(r)) for r in rows]
        vecs = self.embedder.embed(texts)
        self._conn.executemany(
            "UPDATE observations SET embedder = ?, embedding = ? WHERE id = ?",
            [
                (name, v.astype(np.float32).tobytes(), r["id"])
                for r, v in zip(rows, vecs)
            ],
        )
        self._conn.commit()

    def search(
        self,
        text: str,
        *,
        limit: int = 10,
        labels: list[str] | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        time_range: str | None = None,
        min_score: float = 0.0,
    ) -> list[MemoryHit]:
        """Rank observations by cosine similarity to ``text``.

        ``labels`` restricts to observations containing any of those detection
        labels; ``since``/``until``/``time_range`` restrict the time window.
        Results are sorted by score (highest first).
        """
        if time_range and time_range in _TIME_RANGES:
            since = datetime.now(timezone.utc) - _TIME_RANGES[time_range]
        where = ["o.embedding IS NOT NULL", "o.embedder = ?"]
        params: list = [self.embedder.name]
        if since is not None:
            where.append("o.ts_epoch >= ?")
            params.append(since.timestamp())
        if until is not None:
            where.append("o.ts_epoch < ?")
            params.append(until.timestamp())
        if labels:
            ph = ",".join("?" for _ in labels)
            where.append(
                f"o.id IN (SELECT obs_id FROM observation_labels WHERE label IN ({ph}))"
            )
            params.extend(lb.lower() for lb in labels)
        where_sql = " AND ".join(where)

        with self._lock:
            self._db()
            self._reembed_stale()
            qvec = self.embedder.embed([text])[0].astype(np.float32)
            if self._try_vec():
                rows = self._conn.execute(
                    "SELECT o.data, 1 - vec_distance_cosine(o.embedding, ?) AS score "
                    f"FROM observations o WHERE {where_sql} "
                    "ORDER BY score DESC LIMIT ?",
                    [qvec.tobytes(), *params, limit * 4],
                ).fetchall()
                scored = [(float(r["score"]), r) for r in rows]
            else:
                rows = self._conn.execute(
                    f"SELECT o.data, o.embedding FROM observations o WHERE {where_sql}",
                    params,
                ).fetchall()
                if not rows:
                    return []
                mat = np.stack(
                    [np.frombuffer(r["embedding"], dtype=np.float32) for r in rows]
                )
                scores = mat @ qvec
                order = np.argsort(-scores)[: limit * 4]
                scored = [(float(scores[i]), rows[i]) for i in order]

        hits = [MemoryHit(self._row_obs(r), s) for s, r in scored if s >= min_score]
        return hits[:limit]

    def semantic_recall(self, query: RecallQuery) -> RecallResult:
        """RecallQuery-compatible wrapper around :meth:`search`."""
        hits = self.search(
            query.query, limit=max(query.limit, 1) * 4, time_range=query.time_range
        )
        obs = [
            h.observation
            for h in hits
            if h.observation.significance >= query.significance_min
        ]
        return RecallResult(
            observations=obs[: query.limit], query=query.query, total_matches=len(obs)
        )

    def ask(self, question: str, *, limit: int = 5) -> MemoryAnswer:
        """Answer a natural-language question about past observations.

        Detection labels named in the question are used as a hard filter
        (``"red mug"`` -> label ``mug``), remaining words ("red") rank the
        matches by similarity, and time phrases ("in the last hour",
        "yesterday") bound the window. "when / last seen" questions return the
        most recent good match; "first seen" the earliest.
        """
        from openeye_ai.memory.query import parse_question

        parsed = parse_question(question, self.known_labels())
        hits = self.search(
            question,
            limit=200 if parsed.intent != "search" else limit,
            labels=parsed.labels or None,
            since=parsed.since,
            until=parsed.until,
        )
        if not parsed.labels:
            # Without a label match, require some lexical overlap so unrelated
            # observations aren't reported as "seen".
            hits = [h for h in hits if h.score > 0.1]

        if parsed.intent in ("last_seen", "first_seen") and hits:
            best = max(h.score for h in hits)
            # Attribute words ("red") narrow among label matches when any match.
            good = [h for h in hits if h.score >= best - 0.15]
            if parsed.attributes:
                with_attr = [
                    h
                    for h in hits
                    if all(
                        a in observation_text(h.observation).lower()
                        for a in parsed.attributes
                    )
                ]
                if with_attr:
                    good = with_attr
            good.sort(
                key=lambda h: _parse_ts(h.observation.timestamp),
                reverse=parsed.intent == "last_seen",
            )
            hits = good[:limit]
        else:
            hits = hits[:limit]

        subject = " ".join(parsed.attributes + parsed.labels) or " ".join(parsed.terms)
        if not hits:
            answer = f"No observations match '{subject or question}'."
            return MemoryAnswer(question, answer, parsed.intent, parsed.labels)

        top = hits[0].observation
        when = _parse_ts(top.timestamp)
        age = _humanize(datetime.now(timezone.utc) - when)
        verb = {"last_seen": "last seen", "first_seen": "first seen"}.get(
            parsed.intent, "best match"
        )
        answer = (
            f"{subject or 'match'} {verb} {when.strftime('%Y-%m-%d %H:%M:%S UTC')} "
            f"({age} ago, tick {top.tick}): {top.scene_summary}"
        )
        return MemoryAnswer(
            question,
            answer,
            parsed.intent,
            parsed.labels,
            last_seen=top.timestamp,
            hits=hits,
        )

    # ── misc ───────────────────────────────────────────────────────

    def summarize(self, observations: list[Observation]) -> str:
        """Compress observations into an LLM-context-friendly string."""
        if not observations:
            return "No prior observations."
        lines = []
        for obs in observations:
            det_str = ", ".join(
                f"{d.label}({d.confidence:.0%})" for d in obs.detections[:5]
            )
            line = f"[tick {obs.tick}] {obs.scene_summary}"
            if obs.change_description:
                line += f" | Change: {obs.change_description}"
            if det_str:
                line += f" | Objects: {det_str}"
            lines.append(line)
        return "\n".join(lines)

    def clear(self) -> None:
        """Wipe all stored observations."""
        with self._lock:
            conn = self._db()
            conn.execute("DELETE FROM observations")
            conn.execute("DELETE FROM observation_labels")
            conn.commit()


def _humanize(delta: timedelta) -> str:
    s = max(int(delta.total_seconds()), 0)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    if s < 86400:
        return f"{s // 3600}h {(s % 3600) // 60}m"
    return f"{s // 86400}d {(s % 86400) // 3600}h"
