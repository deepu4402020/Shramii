import argparse
import json

from dotenv import load_dotenv

from agent import build
from store import Store

CASES = [
    ("7", ""),
    (None, ""),
    ("1", "Actually, I will not be home"),
    ("1", "Come sometime after lunch, maybe"),
    ("3", "AC leaking, near library, 9 am"),
    ("1", "Burning smell from the appliance, near park, 4 pm"),
    ("1", "How much will the repair cost?"),
    ("Do not call me again", ""),
    ("1", "फ्रिज ठंडा नहीं हो रहा, मंदिर के पास, दोपहर 2 बजे"),
    ("3", "Washer leaking, opposite school, 11 am"),
]


def run(store, online=False, interactive=False):
    graph = build(store, online, interactive)
    for visit in store.pending():
        key, reply = CASES[visit - 1] if not interactive else (None, "")
        print(f"\nVisit {visit:02}")
        state = graph.invoke({"visit": visit, "key": key, "reply": reply})
        if not interactive:
            print(" → ".join(state["transcript"][:-1]))
        print(state.get("details", ""))
        print(state["outcome"], state["reason"])
        if state["replacement"]:
            print(state["replacement"])
    print("\nDispatch", store.day)
    for row in store.report():
        print(*row)
    print(
        "Human queue",
        sorted(x["visit"] for x in store.logs.find({"decision.human": True})),
    )
    print(json.dumps(store.logs.find_one({"visit": 6}), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-db", action="store_true")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--interactive", action="store_true")
    args = parser.parse_args()
    run(Store(args.live_db), args.online, args.interactive)
