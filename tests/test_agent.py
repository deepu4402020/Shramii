import json
import sqlite3

import pytest

from agent import build
from demo import CASES
from details import Details, answer, extract
from store import ROOT, Store
from traces import exercise


def invoke(graph, visit, key, reply=""):
    return graph.invoke({"visit": visit, "key": key, "reply": reply})


def test_campaign():
    store = Store()
    graph = build(store)
    results = [invoke(graph, i, *pair) for i, pair in enumerate(CASES, 1)]
    assert [s["outcome"] for s in results] == [
        "review",
        "review",
        "cancelled",
        "review",
        "review",
        "urgent",
        "review",
        "review",
        "confirmed",
        "moved",
    ]
    assert store.sql(
        "select response from call_responses order by visit"
    ).fetchall() == [(k,) for k, _ in CASES]
    assert results[2]["replacement"]["visit"] == 11
    assert results[3]["details"]["slot"] is None
    assert "full" in results[4]["reason"]
    assert results[5]["details"]["urgent"]
    assert "don't know" in " ".join(results[6]["transcript"])
    assert store.sql("select do_not_call from customers where id=8").fetchone()[0]
    assert results[8]["details"]["landmark"] == "मंदिर के पास"
    assert results[9]["replacement"]["visit"] == 14
    assert {x["visit"] for x in store.logs.find({"decision.human": True})} == {
        1,
        2,
        4,
        5,
        6,
        7,
        8,
    }
    assert store.logs.count_documents({}) == 10
    assert {r[2] for r in store.report()} == {"Kavi", "Nila", "Jay", "Indu"}
    assert store.sql("select slot from schedule where visit=5").fetchone() == ("11",)
    assert not store.pending()


def test_unique_slot():
    store = Store()
    with pytest.raises(sqlite3.IntegrityError):
        store.sql("UPDATE schedule SET tech=1 WHERE visit=2")


def test_cancel_and_optout():
    store = Store()
    graph = build(store)
    assert invoke(graph, 1, "2")["replacement"]["visit"] == 11
    assert invoke(graph, 2, "1", "कॉल मत करें")["human"]
    assert store.sql("select do_not_call from customers where id=2").fetchone()[0]


@pytest.mark.parametrize(
    "q,known",
    [
        ("What is the inspection fee?", True),
        ("फिल्टर की कीमत?", True),
        ("How much will the repair cost?", False),
        ("Warranty?", False),
        ("Is the inspection fee refundable?", False),
        ("Does the filter price include delivery?", False),
    ],
)
def test_faq(q, known):
    assert answer(q)[1] is known


def test_model_failure(monkeypatch):
    def fail(*args):
        raise TimeoutError()

    monkeypatch.setattr("agent.extract", fail)
    store = Store()
    result = invoke(build(store), 1, "1", "washer broken")
    assert result["human"] and "TimeoutError" in result["reason"]
    assert not store.report()


def test_samples():
    rows = (ROOT / "training.jsonl").read_text().splitlines()
    assert len(rows) == 10
    for row in rows:
        sample = json.loads(row)
        Details.model_validate(sample["output"])
        assert extract(sample["input"]) == sample["output"]


def test_trace_scenarios():
    assert len(exercise()) == 2


def test_reask_after_known_fee(monkeypatch):
    responses = iter(
        ["1", "What is the inspection fee?", "AC leaking, near park, 9 am"]
    )
    monkeypatch.setattr("builtins.input", lambda _: next(responses))
    result = build(Store(), interactive=True).invoke({"visit": 1})
    assert result["outcome"] == "confirmed"
    assert "₹250" in " ".join(result["transcript"])


def test_uncertain_cancellation():
    store = Store()
    result = invoke(build(store), 1, "1", "Don't cancel my booking")
    assert result["human"] and not result["replacement"]


@pytest.mark.parametrize("intent", ["stop", "unavailable"])
def test_unsupported_model_intent(monkeypatch, intent):
    from types import SimpleNamespace

    from langchain_core.runnables import RunnableLambda

    prediction = Details(
        problem="washer leaking",
        landmark="near school",
        slot="11",
        intent=intent,
        urgent=False,
        question=None,
    )
    monkeypatch.setattr(
        "details.model",
        lambda: SimpleNamespace(
            with_structured_output=lambda _: RunnableLambda(lambda _: prediction)
        ),
    )
    store = Store()
    result = invoke(
        build(store, online=True), 1, "1", "Washer leaking, near school, 11 am"
    )
    assert result["human"] and result["replacement"] is None
    assert not store.sql("SELECT do_not_call FROM customers WHERE id=1").fetchone()[0]
    assert store.sql("SELECT slot FROM schedule WHERE visit=1").fetchone() == ("09",)


@pytest.mark.parametrize("when", ["9 pm", "11:00 pm", "9 am or 11 am", "after lunch"])
def test_no_unsupported_times(when):
    result = invoke(build(Store()), 1, "1", f"AC leaking, near library, {when}")
    assert result["human"] and not result["details"]["slot"]
