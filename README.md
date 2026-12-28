# Shramii · Repair visit confirmation

A text-only simulation for ten mock visits, three technicians and four standby customers. No phone provider or real customer data. [Watch the three-minute narrated walkthrough](docs/demo.mp4) · [Assignment verification](docs/verification.md) · [Live database output](docs/live-run.txt) · [Integration design](docs/integration.md) · [10 training examples](training.jsonl)

**Hosted LangSmith traces** · [Successful Hindi confirmation](https://aws.smith.langchain.com/public/15158a51-cce0-49f5-9e79-562c8a9cf923/r) · [Failed duplicate attempt](https://aws.smith.langchain.com/public/34cdd36d-fbf7-45ad-bfbc-63c05d980bad/r)

## Run in a few minutes

Use Python 3.12. The first command below assumes a fresh checkout.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python demo.py
python -m pytest -q
python demo.py --interactive
```

Press 1, 2 or 3, leave the line blank for silence, or type an opt-out. For the detail prompt try `Washer leaking, opposite school, 11 am` or `फ्रिज ठंडा नहीं हो रहा, मंदिर के पास, दोपहर 2 बजे`. Interactive mode prompts once per pending visit and allows one additional reply after a supported FAQ. The default run uses fresh SQLite and mongomock stores each time.

### PostgreSQL and MongoDB demo

With Docker Compose running, use these commands in the activated environment.

```sh
docker compose up -d --wait
python demo.py --live-db
CHECK_LIVE_DB=1 python -m pytest -q
docker compose exec -T postgres psql -U postgres -d repairs -c "SET TIME ZONE 'Asia/Kolkata'" -f - < schedule.sql
docker compose exec -T mongo mongosh repairs --quiet --eval 'db.calls.findOne({visit:6})'
docker compose exec -T mongo mongosh repairs --quiet --eval 'db.calls.find({"decision.human":true},{visit:1,"decision.reason":1}).toArray()'
docker compose stop
```

Use dedicated demo databases only. Local ports are 55432 and 57017. This single-worker prototype seeds an empty database once and skips already processed visits. To replay on a fresh day or from scratch, `docker compose down -v` removes this project's disposable database volumes and their data. Then repeat the commands above.

[PostgreSQL schema](schema.sql) · [Tomorrow by technician](schedule.sql). Customers, technicians, visits, waiting list, raw call responses and schedule need joins, foreign keys and transactions. A unique constraint on day, technician and slot covers holds as well as dispatches. A move tries technicians in ID order with SQL savepoints. If none fit, the old row survives. The move or cancellation and standby allocation commit together.

MongoDB keeps a variable-length transcript, optional extracted fields and nested decision in one document per attempt. Its ID joins to the SQL call response. See the [saved urgent document at the end of the run](docs/live-run.txt). SQL commits before MongoDB writes. A crash between writes can leave a missing audit document. The [integration design](docs/integration.md) proposes a transactional outbox for production.

## Agent flow

```mermaid
flowchart TD
    A[Pending visit, not suppressed] --> B[Call agent records response]
    B -->|1, 3 or free text| C[Detail agent extracts typed JSON]
    B -->|2, invalid digit or silence| D[Decision agent]
    C -->|Question| R[Retrieve FAQ and price entry]
    R -->|Supported, ask again once| C
    R -->|Unknown| D
    C -->|Details or risk flags| D
    D -->|Confirm, move or release| S[Save decision and optional standby]
    D -->|Hazard, uncertainty or opt-out| H[Human queue, dispatch blocked]
    H --> S
    S --> M[MongoDB audit document]
```

[agent.py](agent.py) carries visit ID, attempt ID, responses, transcript, details, reason and replacement through LangGraph. The handoff is a persisted queue, with no automatic dispatch or live operator service. [store.py](store.py) calculates tomorrow in India. All technicians can handle any appliance. Four non-overlapping start times are available. Standby customers have pre-approved their designated times. Only a released reservation triggers replacement, in priority order. Explicit absence releases tomorrow's appointment without promising another date.

### LangChain and retrieval

[details.py](details.py) uses a chat prompt and a Pydantic schema. The reproducible offline path uses limited comma-separated Hindi/English patterns, a LangChain test chat model and structured parser. It does no learned inference. For flexible free text, set `OPENAI_API_KEY` in a private `.env` using [.env.example](.env.example) as a template and run `python demo.py --interactive --online`. This sends mock replies to ChatOpenAI with structured output. Use only fictional data. Keyword checks retain urgent and opt-out signals. Unsupported model requests to cancel or suppress calls go to review. Time slots require evidence in the reply. Missing fields and model failures go to review.

The small [FAQ and price list](faq.json) uses phrase retrieval. Ask “What is the inspection fee?” to retrieve ₹250. The online model receives the passage and question. The answer must match the retrieved passage exactly. For a direct fee or hours lookup, the retrieved record itself is the fallback when generation fails to match. A missing or ambiguous match triggers a human handoff. The offline model replays the matching passage. The limited phrase list can miss paraphrases. Prices are fictional.

The optional model path also works with an OpenAI-compatible Ollama server. For a local experiment, set `OPENAI_BASE_URL=http://127.0.0.1:11434/v1`, `OPENAI_API_KEY=ollama`, `OPENAI_MODEL` to an installed chat model and `MODEL_TIMEOUT_SECONDS=120`. Keep the dummy key for local use only. Small models can return valid JSON with an incorrect intent. Tests cover both false cancellations and false opt-outs.

## Observed results

| Visit | Input | Decision and reason |
|---|---|---|
| 1 | 7 | Invalid key saved. Hold for review. |
| 2 | Silence | Null response recorded. Hold for retry. |
| 3 | 1, actually away | Later reply overrides confirmation. Kavi takes 09:00. |
| 4 | After lunch, maybe | No precise slot. Human clarification. |
| 5 | Move to 09:00 | All three occupied. Keep 11:00 on hold. |
| 6 | Burning smell | Urgent human review. No dispatch. |
| 7 | Total repair cost | Unknown. No estimate given. Human follow-up. |
| 8 | Do not call again | Suppress calls. Review booking without calling. |
| 9 | Hindi fridge issue, temple, 14:00 | Indu confirmed with Ira. |
| 10 | Washer leak, school, 11:00 | Jay moves to Ira. Nila takes Asha's 16:00. |

Four dispatches include two replacements. Seven original visits remain on hold. A separate test covers key 2 and the cancellation message. The live constraint check rejected a duplicate booking for technician 1 at 09:00.

## Trace submission

Run `python traces.py --local` to recreate the [successful confirmation](docs/success.json) and [failed duplicate](docs/failure.json) as local callback records. Replaying visit 9 after confirmation raises a real pending-visit error. A business handoff by itself is a successful graph execution.

For new hosted LangSmith traces, set `LANGSMITH_API_KEY` in the Git-ignored `.env`. Set `LANGSMITH_ENDPOINT` to the workspace region if needed. These runs used `https://aws.api.smith.langchain.com`. Keep `LANGSMITH_PROJECT` as a project name. Run `python traces.py`. It traces the two mock runs, reads them back, checks their error status and prints the two workspace URLs. Use `python traces.py --share` to create public links for the two synthetic runs and write them to `docs/langsmith.md`. Keep this option limited to mock data. The model API key is optional for this trace script.
