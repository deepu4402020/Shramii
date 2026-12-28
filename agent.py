from typing import TypedDict
from uuid import uuid4

from langchain_core.exceptions import OutputParserException
from langgraph.graph import END, START, StateGraph
from openai import OpenAIError

from details import answer, extract, flags

MENU = "Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule."
ASK = "What is the appliance problem, nearby landmark and preferred time (09, 11, 14 or 16 IST)? / समस्या, पास की जगह और समय बताएं।"
MESSAGES = {
    "1": "Thanks for confirming.",
    "2": "Your visit is cancelled.",
    "3": "Let me check availability.",
}


class State(TypedDict, total=False):
    visit: int
    key: str | None
    reply: str
    transcript: list[str]
    details: dict
    outcome: str
    reason: str
    human: bool
    replacement: dict | None
    attempt: str


def build(store, online=False, interactive=False):
    def call(s):
        visit = s["visit"]
        if visit not in store.pending():
            raise ValueError("Visit is not pending or is suppressed")
        key = (input(MENU + " ") or None) if interactive else s.get("key")
        msg = MESSAGES.get(
            key, "Invalid key. We will review your booking." if key else "[no answer]"
        )
        if key and (flags(key) != ("visit", False) or len(key) > 1):
            msg = "Understood."
        if interactive and key:
            print(msg)
        attempt = str(uuid4())
        store.sql(
            "INSERT INTO call_responses(attempt,visit,response,outcome) VALUES (?,?,?,?)",
            attempt,
            visit,
            key,
            "received",
        )
        store.db.commit()
        return {
            "key": key,
            "attempt": attempt,
            "transcript": [MENU, key or "[silence]", msg],
        }

    def detail(s):
        dialog = list(s["transcript"])
        if s["key"] in ("1", "3"):
            reply = input(ASK + " ") if interactive else s.get("reply", "")
            dialog.extend([ASK, reply])
        else:
            reply = s["key"]
        store.sql(
            "UPDATE call_responses SET followup=? WHERE attempt=?", reply, s["attempt"]
        )
        store.db.commit()
        try:
            data = extract(reply, online)
            if data["intent"] == "question" and not data["urgent"]:
                response, known = answer(data["question"] or reply, online)
                dialog.append(response)
                if interactive:
                    print(response)
                if known and s["key"] in ("1", "3"):
                    more = input(ASK + " ") if interactive else ""
                    if more:
                        dialog.extend([ASK, more])
                        store.sql(
                            "UPDATE call_responses SET followup=? WHERE attempt=?",
                            reply + "\n" + more,
                            s["attempt"],
                        )
                        store.db.commit()
                        data = extract(more, online)
                elif not known:
                    return {
                        "details": data,
                        "transcript": dialog,
                        "reason": "Question outside FAQ or price list.",
                    }
        except (OpenAIError, OutputParserException, TimeoutError, ValueError) as err:
            intent, urgent = flags(dialog[-1] if len(dialog) > 5 else reply)
            data = {"intent": intent, "urgent": urgent}
            return {
                "details": data,
                "transcript": dialog,
                "reason": f"Model or validation failure ({type(err).__name__}).",
            }
        return {"details": data, "transcript": dialog}

    def decide(s):
        v, key, d = s["visit"], s["key"], s.get("details", {})

        def result(outcome, reason, replacement=None):
            return {
                "outcome": outcome,
                "reason": reason,
                "human": outcome in ("review", "urgent"),
                "replacement": replacement,
            }

        if d.get("intent") == "stop":
            store.sql(
                "UPDATE customers SET do_not_call=TRUE WHERE id=(SELECT customer FROM visits WHERE id=?)",
                v,
            )
        if d.get("urgent"):
            return result(
                "urgent", "Potential hazard. Immediate human review required."
            )
        if d.get("intent") == "stop":
            return result(
                "review", "Calls suppressed. Human to verify booking without calling."
            )
        if key == "2" or d.get("intent") == "unavailable":
            reason = (
                "Customer cancelled."
                if key == "2"
                else "Customer will not be home. Tomorrow’s slot released."
            )
            return result("cancelled", reason, store.release(v))
        if s.get("reason"):
            return result("review", s["reason"])
        if key not in ("1", "3"):
            return result(
                "review",
                "No answer. Hold for retry."
                if not key
                else "No valid keypad selection.",
            )
        if d["intent"] != "visit" or not all(
            d.get(k) for k in ("slot", "problem", "landmark")
        ):
            return result(
                "review", "Unclear availability or missing details. Keep original slot."
            )
        tech, old = store.sql(
            "SELECT tech,slot FROM schedule WHERE visit=?", v
        ).fetchone()
        target = d["slot"]
        if target == old:
            store.sql("UPDATE schedule SET dispatch=TRUE WHERE visit=?", v)
            return result(
                "confirmed", f"Complete details and matching {old}:00 reservation."
            )
        if store.assign(v, target):
            return result(
                "moved",
                f"Requested {target}:00 available. Moved from {old}:00.",
                store.fill(v, tech, old),
            )
        return result(
            "review", f"{target}:00 full. Hold original {old}:00 for human review."
        )

    def handoff(s):
        return {"transcript": s["transcript"] + ["[Queued for human review]"]}

    def save(s):
        store.sql(
            "UPDATE visits SET status=?,reason=? WHERE id=?",
            s["outcome"],
            s["reason"],
            s["visit"],
        )
        store.sql(
            "UPDATE call_responses SET outcome=? WHERE attempt=?",
            s["outcome"],
            s["attempt"],
        )
        store.db.commit()
        dialog = s["transcript"] + [s["reason"]]
        store.logs.insert_one(
            {
                "_id": s["attempt"],
                "visit": s["visit"],
                "day": store.day,
                "transcript": dialog,
                "extracted": s.get("details"),
                "decision": {
                    k: s[k] for k in ("outcome", "human", "reason", "replacement")
                },
            }
        )
        return {"transcript": dialog}

    graph = StateGraph(State)
    for node in (call, detail, decide, handoff, save):
        graph.add_node(node)
    graph.add_edge(START, "call")
    graph.add_conditional_edges(
        "call",
        lambda s: (
            "detail" if s["key"] in ("1", "3") or len(s["key"] or "") > 1 else "decide"
        ),
        ["detail", "decide"],
    )
    graph.add_edge("detail", "decide")
    graph.add_conditional_edges(
        "decide", lambda s: "handoff" if s["human"] else "save", ["handoff", "save"]
    )
    graph.add_edge("handoff", "save")
    graph.add_edge("save", END)
    return graph.compile(name="Repair visit")
