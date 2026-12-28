# Assignment verification

The scripted run used mock customers and the deterministic LangChain test model. On a clean Python 3.12 environment, 20 offline tests and one live database test passed. The [recorded campaign](live-run.txt) used PostgreSQL 16 and MongoDB 7. No real calls were made.

| Requirement | Evidence |
|---|---|
| Calling agent | [Menu and routing](../agent.py) and [tests](../tests/test_agent.py) cover 1, 2, 3, invalid key and silence. All ten responses matched the saved SQL records. |
| Detail agent | [Hindi and English extraction](../details.py) matched all [10 JSONL targets](../training.jsonl) field by field. The optional model path requires separate model configuration. |
| Decision agent | Four dispatches include two eligible standby replacements. Seven original bookings are held. The [live test](../tests/test_live.py) verifies the schedule, ten joined audit documents and database rejection of a conflicting slot. |
| Graph and handoff | [Flow diagram](../README.md#agent-flow) and [case results](../README.md#observed-results) cover all eight requested edge cases. Human review is a persisted queue. |
| Retrieval | [FAQ and prices](../faq.json) cover fees, filters and service hours. Tests check unknown cost, warranty, refund and delivery questions. |
| LangSmith | [Two shared runs](langsmith.md) were read back without credentials. The confirmation succeeded and replaying it failed in the call node. |
| SQL and MongoDB | The [schema](../schema.sql) and [schedule query](../schedule.sql) accompany the [saved document](live-run.txt). The [MongoDB query](../README.md#postgresql-and-mongodb-demo) returned visits 1, 2, 4, 5, 6, 7 and 8. |
| Integration | [Design page](integration.md) covers APIs, signed webhooks, data ownership, retries and reconciliation. |
| Video | The [narrated walkthrough](demo.mp4) decoded successfully with H.264 video and AAC audio. Duration is 3 minutes. |

## Reproduce

Follow the [setup](../README.md#run-in-a-few-minutes), then run the [database demo](../README.md#postgresql-and-mongodb-demo) with empty demo databases. The live test assumes the ten scripted replies, including their ordering. It rolls back the conflicting write. Without `CHECK_LIVE_DB=1` the database test is skipped.
