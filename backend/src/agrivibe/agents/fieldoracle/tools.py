from langchain.tools import BaseTool, tool
from langchain_core.documents import Document
from langchain_core.vectorstores import VectorStore

from agrivibe.core.reranker import Reranker
from agrivibe.db.vectorstore import Category, Status, search_chunks


def passage_label(doc: Document) -> str:
    """Says where a passage comes from: its record id, file, page, document id, status and date.

    This is what the model reads above each passage, so it can cite the id and say which document and which
    date an answer rests on. Chunks indexed before Case 6 have no status or date and read as current, undated.
    """
    meta = doc.metadata
    date = meta.get("effective_from") or "undated"
    return (
        f"[{doc.id}] {meta['source']}, page {meta['page']}, "
        f"document {meta.get('doc_id', 'unknown')} ({meta.get('status', 'current')}, effective {date})"
    )


def format_passages(docs: list[Document]) -> str:
    """Formats retrieved chunks as text for the model to read.

    Args:
        docs: The retrieved chunks.

    Returns:
        One block per chunk, headed by `passage_label` so the model has an exact id to cite and
        knows how old the document is.
    """
    if not docs:
        return "No passages found."
    return "\n\n".join(passage_label(doc) + "\n" + doc.page_content for doc in docs)


def make_search_tool(vector_store: VectorStore, k: int, reranker: Reranker | None = None) -> BaseTool:
    """Wraps the vector store search as a tool the agent can call.

    Args:
        vector_store: The store to search.
        k: The number of passages each search returns.
        reranker: Re-scores the vector hits before the best k are kept. None turns reranking off.

    Returns:
        The `search_knowledge` tool.
    """
    @tool(response_format="content_and_artifact", parse_docstring=True)
    def search_knowledge(
        query: str, category: Category | None = None, status: Status = "current"
    ) -> tuple[str, list[Document]]:
        """Search the FieldOracle knowledge base for passages about a question.

        Args:
            query: What to search for, written as a short search query, not the farmer's full message.
            category: Limit the search to one document class. cultivation_guide covers how to grow a
                crop. policy covers government circulars, subsidies and mandates. farm_record covers
                what happened on a specific registered field. Leave empty to search everything.
            status: current searches the documents in force today, and is right for any question about
                now. old searches documents that a newer one replaced. Use old only when the farmer asks
                about the past, such as last season, last year, or what a rule used to be.

        Returns:
            The passages as text for the model, and the documents themselves as the artifact.
        """
        docs = [doc for doc, _score in search_chunks(vector_store, query, k, category, reranker, status)]
        # The model reads the text. The documents ride along as the artifact, in reranked
        # order, so the service can return the cited passages without searching again.
        return format_passages(docs), docs

    return search_knowledge
