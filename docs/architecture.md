# Architecture

Two diagrams: the services and where they run, and what happens to one message. Both are Mermaid, so GitHub draws
them.

## The services

```mermaid
flowchart LR
    farmer([Farmer's browser])

    subgraph ec2["EC2 instance (Docker Compose)"]
        direction LR
        frontend["frontend<br/>Gradio, port 7860<br/>public"]
        backend["backend<br/>FastAPI, port 8000<br/>private"]
        fieldsat["fieldsat<br/>MCP server, port 8001<br/>private"]
        frontend -->|"POST /chat"| backend
        backend -->|"MCP tools"| fieldsat
    end

    farmer -->|"HTTP 7860"| frontend

    backend -->|"chat model, embeddings, moderation"| openai[(OpenAI)]
    backend -->|"vector search, rerank"| pinecone[(Pinecone)]
    backend -->|"traces, scores"| langfuse[(Langfuse)]
    fieldsat -->|"satellite"| copernicus[(Copernicus)]
    fieldsat -->|"weather"| openmeteo[(Open-Meteo)]
```

Only the frontend is reachable from the internet. The backend and FieldSat have no published port, so they can only be
reached by the other containers. SSH is open to one IP address. Secrets are in `.env` on the server.

## One message through the backend

```mermaid
flowchart TD
    msg["Farmer's message"] --> g1["Guardrails in<br/>injection check, moderation,<br/>NIC and phone redaction"]
    g1 -->|"blocked"| refuse["Standard refusal<br/>no model called"]
    g1 --> orch["Orchestrator<br/>reads the prompt and the tool docstrings,<br/>picks the tools"]

    mem[("Central memory<br/>requirements and findings<br/>saved farm in the store")] <--> orch

    orch --> sr["save_requirements"]
    orch --> lf["list_fields"]
    orch --> w["ask_weather_agent"]
    orch --> fc["ask_farm_context_agent"]
    orch --> k["ask_knowledge_agent<br/>(FieldOracle)"]
    orch --> adv["ask_advisory_agent<br/>return_direct"]

    w --> fs["FieldSat"]
    fc --> fs
    lf --> fs
    fs --> fence1["Tool output fence"]
    fence1 --> orch

    k --> search["search_knowledge<br/>status filter: current by default"]
    search --> pc[("Pinecone")]
    search --> fence2["Passage fence"]
    fence2 --> k
    k --> orch

    adv --> dose["Dose range check"]
    dose --> out
    orch --> out["Guardrails out<br/>redact the reply"]
    out --> answer["Answer, tools called,<br/>findings with sources"]
```

How to read it:

- The orchestrator has no routing code. It reads its system prompt and each tool's docstring and chooses.
- Each specialist wrapper catches its own errors and writes a failed finding with no data, so one broken specialist
  does not end the answer and nothing is invented.
- Specialists write to `findings`. The advisory agent reads all of them, and its answer is the reply as written.
- `findings` is cleared at the start of every message, so one question's evidence never leaks into the next.
- Case 3 adds the boxes called guardrails and fences. Case 6 adds the status filter and the document, status and
  date on each source.
