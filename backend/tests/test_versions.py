"""Case 6, Old and New Documents: what upload stores, what search returns by default, and what a citation shows.

The PDFs are the real ones from evals/corpus.py: the 2025 circular (old, Rs. 25,000 per hectare) and the amended
2026 circular (current, Rs. 20,000 per hectare). The models are scripted, so the tests check what the agent is
given and what the API returns; the `versions` items in evals/golden.jsonl check what a real model does with it.
"""

from datetime import date

import pytest
from langchain_core.documents import Document
from langchain_core.messages import AIMessage

from agrivibe.agents.fieldoracle.tools import make_search_tool
from agrivibe.db.vectorstore import search_chunks, source_fields
from evals.corpus import SHARED
from tests.test_chat import calls, chat, use_orchestrator

OLD = next(d for d in SHARED if d.path.endswith("circular_2025.pdf"))
NEW = next(d for d in SHARED if d.path.endswith("circular_2026_amended.pdf"))


def upload_doc(client, doc, **override):
    fields = {"category": doc.category, "status": doc.status, "effective_from": doc.effective_from, **override}
    return client.post(
        "/documents", files={"file": (doc.file.name, doc.file.read_bytes(), "application/pdf")}, data=fields
    )


def upload_both(client):
    assert upload_doc(client, OLD).status_code == 201
    assert upload_doc(client, NEW).status_code == 201


def test_an_upload_carries_its_status_and_date(client, vector_store):
    body = upload_doc(client, OLD).json()

    assert (body["status"], body["effective_from"]) == ("old", "2025-10-01")
    metadata = [chunk["metadata"] for chunk in vector_store.store.values()]
    assert metadata
    assert {(m["status"], m["effective_from"], m["doc_id"]) for m in metadata} == {("old", "2025-10-01", body["doc_id"])}


def test_status_and_date_default_to_current_and_today(client):
    body = client.post(
        "/documents", files={"file": (NEW.file.name, NEW.file.read_bytes(), "application/pdf")},
        data={"category": "policy"},
    ).json()

    assert (body["status"], body["effective_from"]) == ("current", date.today().isoformat())


@pytest.mark.parametrize("field", [{"status": "ancient"}, {"effective_from": "last season"}])
def test_a_bad_status_or_date_is_rejected(client, field):
    assert upload_doc(client, OLD, **field).status_code == 422


def test_the_same_pdf_twice_does_not_add_records(client, vector_store):
    upload_doc(client, OLD)
    first = len(vector_store.store)
    upload_doc(client, OLD)

    assert len(vector_store.store) == first


def test_uploading_it_again_as_old_updates_the_records_in_place(client, vector_store):
    upload_doc(client, NEW)
    first = len(vector_store.store)
    upload_doc(client, NEW, status="old")

    assert len(vector_store.store) == first
    assert {chunk["metadata"]["status"] for chunk in vector_store.store.values()} == {"old"}


def hits(client, **body):
    return client.post("/search", json={"query": "subsidy rate per hectare", "k": 20, **body}).json()["hits"]


def test_search_uses_current_documents_by_default(client):
    upload_both(client)

    found = hits(client)

    assert found
    assert {hit["status"] for hit in found} == {"current"}
    assert {hit["source"] for hit in found} == {NEW.file.name}


def test_search_can_ask_for_old_documents_or_both(client):
    upload_both(client)

    assert {hit["source"] for hit in hits(client, status="old")} == {OLD.file.name}
    assert {hit["status"] for hit in hits(client, status=None)} == {"current", "old"}


def test_a_search_hit_shows_its_document_and_date(client):
    upload_both(client)

    hit = hits(client, status="old")[0]

    assert hit["doc_id"] and hit["id"].startswith(hit["doc_id"])
    assert hit["effective_from"] == "2025-10-01"


def search(vector_store, **args):
    """What the model is handed when it calls search_knowledge, as the agent's tool node runs it."""
    tool = make_search_tool(vector_store, k=20)
    return tool.invoke({"name": "search_knowledge", "args": {"query": "subsidy rate", **args}, "id": "1",
                        "type": "tool_call"})


def test_the_model_reads_each_passage_with_its_document_status_and_date(client, vector_store):
    upload_both(client)

    current = search(vector_store).content
    old = search(vector_store, status="old").content

    assert "(current, effective 2026-11-01)" in current
    assert "(old" not in current
    assert "Rs. 20,000" in current
    assert "(old, effective 2025-10-01)" in old
    assert "Rs. 25,000" in old
    assert "Rs. 20,000" not in old


def test_a_chunk_indexed_before_case_6_is_skipped_by_default_but_reads_as_current(vector_store):
    vector_store.add_documents([Document(id="legacy-0", page_content="Old record.", metadata={
        "source": "legacy.pdf", "page": 1, "category": "policy", "chunk_id": 0})])

    assert search_chunks(vector_store, "record", 4) == []  # needs a re-upload: scripts/upload_corpus.py
    (doc, _score), = search_chunks(vector_store, "record", 4, status=None)
    assert (source_fields(doc)["status"], source_fields(doc)["effective_from"]) == ("current", "")


def knowledge_script(vector_store, status, found=True):
    """The orchestrator asks the knowledge agent; the knowledge agent searches once and cites the first hit."""
    chunk = next(
        record_id for record_id, c in vector_store.store.items()
        if c["metadata"]["status"] == (status or "current")
    )
    sentence = {"sentence": "The rate is in the circular.", "citations": [chunk]}
    return {
        "orchestrator": [calls(("ask_knowledge_agent", {"question": "What is the subsidy rate?"})),
                         AIMessage(content="Done.")],
        "knowledge": [
            calls(("search_knowledge", {"query": "subsidy rate", **({"status": status} if status else {})})),
            calls(("CitedAnswer", {"found": found, "sentences": [sentence] if found else []})),
        ],
    }, chunk


def test_a_citation_in_the_chat_names_the_document_its_status_and_date(client, vector_store):
    upload_both(client)
    script, chunk = knowledge_script(vector_store, "old")
    use_orchestrator(vector_store, **script)

    body = chat(client, "What was the subsidy rate last season?")

    knowledge = body["findings"]["knowledge"]
    (source,) = knowledge["sources"]
    assert (source["id"], source["source"], source["status"], source["effective_from"]) == (
        chunk, OLD.file.name, "old", "2025-10-01")
    assert source["doc_id"] and chunk.startswith(source["doc_id"])
    assert f"[{chunk}] {OLD.file.name} (old, effective 2025-10-01)" in knowledge["summary"]


def test_the_current_search_cites_the_current_document(client, vector_store):
    upload_both(client)
    script, _chunk = knowledge_script(vector_store, None)
    use_orchestrator(vector_store, **script)

    body = chat(client, "What is the current subsidy rate?")

    (source,) = body["findings"]["knowledge"]["sources"]
    assert (source["source"], source["status"], source["effective_from"]) == (NEW.file.name, "current", "2026-11-01")


def test_a_question_the_documents_do_not_cover_says_so_plainly(client, vector_store):
    upload_both(client)
    script, _ = knowledge_script(vector_store, None, found=False)
    use_orchestrator(vector_store, **script)

    body = chat(client, "What is the minimum price paid for paddy?")

    knowledge = body["findings"]["knowledge"]
    assert knowledge["summary"] == "The knowledge base does not cover this."
    assert knowledge["data"]["found"] is False
    assert knowledge["sources"] == []
