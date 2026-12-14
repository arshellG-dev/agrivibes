# AgriVibe

AgriVibe is a multi-agent assistant for Sri Lankan farmers. An orchestrator reads the farmer's question and calls
specialists as tools: weather and field health from FieldSat (satellite and weather data over MCP), cited answers from
documents (FieldOracle, with Pinecone), and a final recommendation from the advisory agent. Every run is traced in
Langfuse.

This fork adds two extensions:

- **Case 3, Safety Net.** Prompt-injection and personal-data guardrails on the way in, on tool output and on documents,
  with redaction in logs and traces. An attack suite and golden items back it up.
- **Case 6, Old and New Documents.** Documents carry a status (`current` or `old`) and a date. Search uses current
  documents by default, answers can still be about the past, and every source shows its document, status and date.

**Live demo:** http://54.252.226.244:7860 (kept running until the viva).

**Demo video (about 7 minutes):** https://drive.google.com/file/d/1zctO8Xw71CXgajTjlLdHd-6m5n4QHwz8/view?usp=sharing

| Read | What is in it |
|---|---|
| [docs/extension.md](docs/extension.md) | The problem, the design, where it plugs in, alternatives, trade-offs and the documented limitation |
| [docs/architecture.md](docs/architecture.md) | Architecture diagrams |
| [docs/evaluation.md](docs/evaluation.md) | Automated results and the manual evaluation on the deployed system, with Langfuse trace links |
| [docs/deployment.md](docs/deployment.md) | How it is deployed on EC2, cost control and the teardown plan |

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- Docker with Compose v2
- OpenAI and Pinecone API keys
- Copernicus Data Space OAuth client credentials
- Langfuse keys (`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`), free Hobby plan

Copy `.env.example` to `.env` and fill in the keys. This fork adds **no new environment variables**: Case 3 and Case 6
use the settings the starter already had. The ones you may want to change are `LANGFUSE_ENVIRONMENT` (`production` on a
server), `MODERATION` (`false` if your OpenAI key cannot call the Moderations endpoint), `MAX_DOSE_KG_PER_HA` (default
150, the dose check) and `SEARCH_K` (passages per search, default 4).

## Run locally

```bash
cd fieldsat
uv sync
cp .env.example .env
uv run fieldsat --transport http --port 8001
```

```bash
cd backend
uv sync
cp .env.example .env
uv run fastapi dev
```

```bash
cd frontend
uv sync
cp .env.example .env
AGRIVIBE_BACKEND_MODE=lesson2 uv run python app.py
```

## Run with Docker Compose

```bash
cp .env.example .env
docker compose up -d --build
```

The app runs at http://localhost:7860.

## Tests

```bash
cd backend && uv run pytest
cd frontend && uv run pytest
cd fieldsat && uv run pytest
```

## Evaluations

The golden set is in `backend/evals/golden.jsonl` (27 items). From `backend/`:

```bash
uv run python -m evals.run_evals --set smoke --runs 2 --no-langfuse --no-pinecone
uv run python -m evals.gate
```

`--set` takes a tag (`smoke`, the default; `safety`; `versions`; `lookalike`), an item id, or `full` for all 27 items. CI runs the
smoke set and the gate on every pull request that changes `backend/src` or `backend/evals`. The attack and version
tests run offline with scripted models: `uv run pytest tests/test_attacks.py tests/test_versions.py`.

## Load the documents

With a backend running, `cd backend && uv run python scripts/upload_corpus.py` uploads the sample and extra PDFs, each
with its category, status and date. Uploading the same PDF again updates its records and adds no new ones. The
`--attack` flag also uploads the poisoned PDFs, for demonstrations only.

## Deploy

See [docs/deployment.md](docs/deployment.md).
