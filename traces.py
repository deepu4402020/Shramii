"""Two actual graph invocations. The second deliberately violates the pending-visit guard."""

import json
import os
import sys
import time
from pathlib import Path
from uuid import uuid4

import langsmith as ls
from dotenv import load_dotenv
from langchain_core.tracers.langchain import wait_for_all_tracers
from langchain_core.tracers.run_collector import RunCollectorCallbackHandler
from langsmith.utils import LangSmithNotFoundError

from agent import build
from demo import CASES
from store import Store


def exercise(callbacks=None):
    graph = build(Store())
    key, reply = CASES[8]
    ids = []
    for label in ("Hindi confirmation", "Rejected duplicate"):
        run_id = uuid4()
        ids.append(run_id)
        try:
            result = graph.invoke(
                {"visit": 9, "key": key, "reply": reply},
                config={"run_id": run_id, "run_name": label, "callbacks": callbacks},
            )
        except ValueError as error:
            if label != "Rejected duplicate" or "not pending" not in str(error):
                raise
            print(label, error)
        else:
            assert label == "Hindi confirmation" and result["outcome"] == "confirmed"
            print(label, result["reason"])
    return ids


def verified_run(client, run_id, failed):
    # The API may briefly lag behind the tracing upload.
    for _ in range(15):
        try:
            run = client.read_run(run_id)
        except LangSmithNotFoundError:
            pass
        else:
            if run.end_time:
                if bool(run.error) != failed:
                    raise ValueError(f"Unexpected trace outcome for {run_id}")
                return run
        time.sleep(1)
    raise TimeoutError(f"Trace {run_id} has not finished indexing")


if __name__ == "__main__":
    if "--local" in sys.argv:
        recorder = RunCollectorCallbackHandler()
        with ls.tracing_context(enabled=False):
            exercise([recorder])

        def summary(run):
            return {
                "name": run.name,
                "id": str(run.id),
                "start": str(run.start_time),
                "end": str(run.end_time),
                "error": run.error.partition("Traceback")[0].strip()
                if run.error
                else None,
                "children": [summary(child) for child in run.child_runs],
            }

        for run in recorder.traced_runs:
            data = dict(summary(run), inputs=run.inputs, outputs=run.outputs)
            file = "failure.json" if run.error else "success.json"
            (Path(__file__).parent / "docs" / file).write_text(
                json.dumps(data, indent=2, ensure_ascii=False)
            )
        sys.exit()
    load_dotenv()
    if not os.getenv("LANGSMITH_API_KEY"):
        raise SystemExit("Set LANGSMITH_API_KEY in .env to record hosted runs.")
    project = os.getenv("LANGSMITH_PROJECT", "shramii-repair-demo")
    client = ls.Client()
    with ls.tracing_context(enabled=True, project_name=project, client=client):
        runs = exercise()
        wait_for_all_tracers()
    client.flush()
    verified = [verified_run(client, run_id, i == 1) for i, run_id in enumerate(runs)]
    links = []
    for run in verified:
        if "--share" in sys.argv:
            url = client.share_run(run.id)
        else:
            url = client.get_run_url(run=run, project_name=project)
        print(run.name, url)
        links.append(f"- [{run.name}]({url})")
    if "--share" in sys.argv:
        (Path(__file__).parent / "docs" / "langsmith.md").write_text(
            "# Hosted LangSmith traces\n\n" + "\n".join(links) + "\n"
        )
