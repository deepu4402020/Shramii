"""Opt-in checks on a disposable database after python demo.py --live-db."""

import os

import psycopg
import pytest

from demo import CASES
from store import Store


@pytest.mark.skipif(
    os.getenv("CHECK_LIVE_DB") != "1", reason="requires seeded Docker databases"
)
def test_persisted_campaign():
    store = Store(live=True)
    try:
        assert not store.pending()
        assert store.sql("SELECT count(*) FROM technicians").fetchone() == (3,)
        assert store.sql(
            "SELECT count(*), count(assigned) FROM waiting_list"
        ).fetchone() == (4, 2)
        rows = store.sql(
            "SELECT visit, attempt, response, outcome FROM call_responses ORDER BY visit"
        ).fetchall()
        assert len(rows) == len(CASES) == store.logs.count_documents({}) == 10
        for visit, attempt, key, outcome in rows:
            assert key == CASES[visit - 1][0]
            doc = store.logs.find_one({"_id": attempt, "visit": visit})
            assert doc["transcript"] and doc["decision"]["outcome"] == outcome
            assert doc["decision"]["reason"]
        assert store.logs.find_one({"visit": 6})["extracted"]["urgent"]
        assert {d["visit"] for d in store.logs.find({"decision.human": True})} == {
            1,
            2,
            4,
            5,
            6,
            7,
            8,
        }
        assert [row[:3] for row in store.report()] == [
            ("Asha", "16:00", "Nila"),
            ("Ira", "09:00", "Kavi"),
            ("Ira", "11:00", "Jay"),
            ("Ira", "14:00", "Indu"),
        ]
        with pytest.raises(psycopg.errors.UniqueViolation):
            store.sql("UPDATE schedule SET tech=1 WHERE visit=2")
    finally:
        store.db.rollback()
        store.db.close()
        store.client.close()
