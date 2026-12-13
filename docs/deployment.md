# Deployment guide

AgriVibe runs on one AWS EC2 instance with Docker Compose: three containers (`fieldsat`, `backend`, `frontend`). Only
the frontend is public. This guide builds it from nothing, says how to check it, how to update it, and how to tear it
down so it stops costing money.

Deployed frontend: http://54.252.226.244:7860 (the address changes if the instance is stopped and started).

## What you need

- An AWS account, with a budget alert set before anything else (see "Cost control").
- Keys for OpenAI, Pinecone, Copernicus and Langfuse. They go in `.env` on the server. They never go in Git.
- The Pinecone index already holds the documents (see "Load the documents").

## 1. Create the server

In the EC2 console, region Sydney (`ap-southeast-2`):

| Setting | Value |
|---|---|
| Image | Ubuntu 24.04 |
| Type | `t3.small` (2 GB of memory) |
| Disk | 20 GiB gp3 |
| Key pair | a new one, saved on your computer, never shared |
| Security group, inbound | SSH (22) from **My IP** only; custom TCP 7860 from anywhere. Nothing else. |

Ports 8000 (backend) and 8001 (FieldSat) are never opened. Compose does not publish them, so they are only reachable
from the other containers.

## 2. Prepare the machine

Connect with SSH, then add swap so a build or a busy moment does not run out of memory on 2 GB:

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

Install Docker from Docker's own apt repository (follow the current steps at docs.docker.com/engine/install/ubuntu),
then let your user run it:

```bash
sudo usermod -aG docker $USER
```

Log out and in again, and check `docker compose version`.

## 3. Get the code and the secrets

```bash
git clone https://github.com/arshellG-dev/agrivibes.git
cd agrivibes
cp .env.example .env
nano .env
chmod 600 .env
```

`.env` names the settings below. The values are yours, and `.env` stays on the server.

| Setting | Meaning |
|---|---|
| `OPENAI_API_KEY` | chat model, embeddings, moderation |
| `PINECONE_API_KEY` | the knowledge index |
| `COPERNICUS_CLIENT_ID`, `COPERNICUS_CLIENT_SECRET` | FieldSat's live satellite data |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | traces and scores |
| `LANGFUSE_ENVIRONMENT=production` | marks the server's traces as production (this is also the compose default) |
| `MODERATION=true` | the moderation guardrail (it fails open, see below) |
| `FRONTEND_PORT=7860` | the one published port |

There is no auto-reload. The containers start `uvicorn` with one worker and no `--reload`, and `restart:
unless-stopped` brings them back after a crash or a reboot.

## 4. Start it

```bash
docker compose up -d --build
docker compose ps
```

All three services should show `healthy`. The backend waits for FieldSat, and the frontend waits for the backend.

## 5. Load the documents

The knowledge index is in Pinecone, not on the server, so it is loaded once from any computer that has the repo and a
`.env`, by starting the backend locally and running:

```bash
cd backend
uv run python scripts/upload_corpus.py
```

The same PDF twice does not add records; it updates them. The server and the local machine share the index, so there
is nothing to upload on the server itself.

## 6. Check it

| Check | Expected |
|---|---|
| `http://<public-ip>:7860` in a browser (also from a phone off your Wi-Fi) | the chat page loads |
| `http://<public-ip>:8000/health` and `:8001` from outside | no answer |
| Ask "What is the fertiliser subsidy rate?" | a cited answer with the document, status and date |
| Langfuse, filter environment `production` | the trace of that question |
| `docker compose logs backend` | no keys or personal numbers in the lines |

The manual evaluation in `docs/evaluation.md` was run against this deployment, with a Langfuse trace for each
scenario.

## What happens when something is down

| Failure | What the farmer sees | Why |
|---|---|---|
| FieldSat container stopped | The answer says the field data is unavailable. No numbers are invented. (Scenario F1) | Each specialist wrapper catches the error and saves a failed finding with empty data. |
| Moderation returns an error (the coursework key gets 403) | The message is answered normally. | The guardrail fails open and records `moderation_unavailable`. The injection check and redaction still run. |
| Backend restarted | Conversations start again, and the saved field is forgotten. | Memory is in the process (checkpointer and store). It is a documented limit of one worker. |
| Pinecone or OpenAI unreachable | A failed-tool message, not an invented answer. | Same wrapper. |

## Update the server

```bash
ssh -i <key> ubuntu@<public-ip>
cd agrivibes
git pull
docker compose up -d --build
docker compose ps
```

If SSH stops working, your home IP changed. In the security group, edit the SSH rule and pick **My IP** again.

## Cost control

- **AWS budget alert.** In Billing, Budgets, create a monthly cost budget with a small limit and an email alert at 50%
  and 100%. Do this before launching.
- **OpenAI spending limit.** In the OpenAI project's limits, set a monthly budget and an alert. A runaway loop is the
  main risk, and the backend also caps each turn (`ModelCallLimitMiddleware` and `ToolCallLimitMiddleware` in
  `core/guardrails.py`).
- **Size.** One `t3.small` and a 20 GiB disk. Nothing else in the account is running.

## Teardown plan

Do this after the viva, in this order:

1. Remove the poisoned demo records from Pinecone if they were uploaded (`upload_corpus.py --attack` adds them), then
   delete the records or the index in the Pinecone console if the project is finished.
2. On the server, `docker compose down`.
3. In the EC2 console, **terminate** the instance (stopping it still bills for the disk). Check under Volumes that its
   disk is gone.
4. Delete the security group and the key pair, and delete the key file from your computer.
5. Revoke or rotate the keys that were on the server: the OpenAI key, the Pinecone key, the Copernicus client secret
   and the Langfuse keys.
6. Next day, check Billing and Cost Explorer show nothing running, then delete the budget if you want.

## Known limits of this deployment

- HTTP only, no HTTPS and no login: anyone with the address can use the app and spend the OpenAI budget.
- The public address changes if the instance is stopped and started, because it has no fixed address.
- One instance, one backend worker, no backups: it is a demonstration, not a production system.
- The frontend sends one fixed user id, so every visitor shares one saved field.
