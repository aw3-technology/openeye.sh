"""SQLite memory store: JSONL migration, semantic search, question answering."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
from openeye_ai.memory.embeddings import HashingEmbedder, get_embedder
from openeye_ai.memory.query import parse_question
from openeye_ai.memory.store import ObservationMemoryStore
from openeye_ai.schema import BBox, DetectedObject, Observation, RecallQuery


def _obs(tick, labels, summary, *, minutes_ago=0.0):
    ts = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat()
    return Observation(
        tick=tick,
        timestamp=ts,
        detections=[
            DetectedObject(label=lb, confidence=0.9, bbox=BBox(x=0, y=0, w=0.1, h=0.1))
            for lb in labels
        ],
        scene_summary=summary,
        tags=list(labels),
    )


def _store(tmp_path):
    return ObservationMemoryStore(tmp_path / "mem.db", embedder=HashingEmbedder())


def test_hashing_embedder_deterministic_and_normalised():
    e = HashingEmbedder()
    a, b = e.embed(["red mug on desk", "red mug on desk"])
    assert np.allclose(a, b)
    assert abs(np.linalg.norm(a) - 1.0) < 1e-5
    q = e.embed(["mug"])[0]
    near, far = e.embed(["a red mug", "a person walking"])
    assert q @ near > q @ far


def test_get_embedder_hash_env(monkeypatch):
    monkeypatch.setenv("OPENEYE_MEMORY_EMBEDDER", "hash")
    assert get_embedder().name.startswith("hash")


def test_migrates_legacy_jsonl(tmp_path):
    legacy = tmp_path / "observations.jsonl"
    legacy.write_text(
        _obs(1, ["cup"], "cup on table").model_dump_json()
        + "\n\nnot json\n"
        + _obs(2, ["person"], "person enters").model_dump_json()
        + "\n"
    )
    store = ObservationMemoryStore(
        tmp_path / "observations.db", embedder=HashingEmbedder()
    )
    assert store.count() == 2
    # non-destructive: the JSONL is kept byte-for-byte
    assert legacy.read_text().count("\n") == 4
    # second open does not duplicate
    store.close()
    again = ObservationMemoryStore(
        tmp_path / "observations.db", embedder=HashingEmbedder()
    )
    assert again.count() == 2
    # unembedded migrated rows are embedded lazily on search
    hits = again.search("cup", limit=1)
    assert hits and hits[0].observation.tick == 1


def test_jsonl_path_argument_uses_sibling_db(tmp_path):
    store = ObservationMemoryStore(tmp_path / "obs.jsonl")
    assert store.path == tmp_path / "obs.db"


def test_search_ranks_and_filters(tmp_path):
    s = _store(tmp_path)
    s.store(_obs(1, ["mug"], "red mug on the desk", minutes_ago=30))
    s.store(_obs(2, ["person"], "person walking past", minutes_ago=20))
    s.store(_obs(3, ["laptop"], "laptop open on desk", minutes_ago=10))
    hits = s.search("coffee mug", limit=3)
    assert hits[0].observation.tick == 1
    only_laptop = s.search("desk", labels=["laptop"])
    assert [h.observation.tick for h in only_laptop] == [3]
    recent = s.search("desk", since=datetime.now(timezone.utc) - timedelta(minutes=15))
    assert [h.observation.tick for h in recent] == [3]


def test_ask_last_seen_red_mug(tmp_path):
    s = _store(tmp_path)
    s.store(_obs(1, ["mug"], "red mug on the desk", minutes_ago=120))
    s.store(_obs(2, ["mug"], "blue mug by the sink", minutes_ago=60))
    s.store(_obs(3, ["mug", "person"], "person holding a red mug", minutes_ago=30))
    s.store(_obs(4, ["mug"], "blue mug on shelf", minutes_ago=5))
    s.store(_obs(5, ["person"], "person leaves", minutes_ago=1))
    ans = s.ask("When was the red mug last seen?")
    assert ans.intent == "last_seen"
    assert ans.labels == ["mug"]
    assert ans.hits[0].observation.tick == 3
    assert "last seen" in ans.answer

    ans_any = s.ask("when was a mug last seen")
    assert ans_any.hits[0].observation.tick == 4

    first = s.ask("when was the mug first seen")
    assert first.hits[0].observation.tick == 1


def test_ask_time_window_and_no_match(tmp_path):
    s = _store(tmp_path)
    s.store(_obs(1, ["dog"], "dog in the yard", minutes_ago=300))
    assert s.ask("was a dog seen in the last hour?").hits == []
    assert s.ask("dog in the last 6 hours").hits[0].observation.tick == 1
    assert "No observations" in s.ask("giraffe").answer


def test_parse_question():
    p = parse_question("When was the red mug last seen today?", ["mug", "cell phone"])
    assert p.labels == ["mug"] and p.attributes == ["red"] and p.intent == "last_seen"
    assert p.since is not None
    p2 = parse_question("any cell phones in the past 2 hours", ["cell phone"])
    assert p2.labels == ["cell phone"]
    assert (datetime.now(timezone.utc) - p2.since) > timedelta(minutes=119)


def test_semantic_recall_query_compat(tmp_path):
    s = _store(tmp_path)
    s.store(_obs(1, ["mug"], "mug on desk"))
    res = s.semantic_recall(RecallQuery(query="mug", limit=5))
    assert res.total_matches >= 1 and res.observations[0].tick == 1
    # keyword recall still works and clear wipes everything
    assert s.recall(RecallQuery(query="desk")).total_matches == 1
    s.clear()
    assert s.count() == 0 and s.known_labels() == []


def test_default_path_follows_openeye_home(tmp_openeye_home, monkeypatch):
    """Module-level stores resolve the home dir at use time, never at import."""
    monkeypatch.delenv("OPENEYE_MEMORY_DB", raising=False)
    store = ObservationMemoryStore(embedder=HashingEmbedder())
    store.store(_obs(1, ["cup"], "cup"))
    assert store.path == tmp_openeye_home / "memory" / "observations.db"
    assert store.path.exists()
    store.close()


def test_failed_migration_rolls_back_and_keeps_jsonl(tmp_path, monkeypatch):
    legacy = tmp_path / "observations.jsonl"
    legacy.write_text(_obs(1, ["cup"], "cup").model_dump_json() + "\n")
    original = legacy.read_bytes()

    def boom(self, obs, embed=True):
        raise RuntimeError("disk full")

    monkeypatch.setattr(ObservationMemoryStore, "_insert", boom)
    store = ObservationMemoryStore(
        tmp_path / "observations.db", embedder=HashingEmbedder()
    )
    assert store.count() == 0
    assert legacy.read_bytes() == original
    monkeypatch.undo()
    store.close()
    again = ObservationMemoryStore(
        tmp_path / "observations.db", embedder=HashingEmbedder()
    )
    assert again.count() == 1  # retried on next open since it never committed
