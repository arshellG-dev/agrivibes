from typing import Literal

from langchain_core.documents import Document
from langchain_core.vectorstores import VectorStore
from langchain_openai import OpenAIEmbeddings
from langchain_pinecone import PineconeVectorStore
from pinecone import Pinecone, ServerlessSpec

from agrivibe.config import Settings
from agrivibe.core.reranker import Reranker, rerank

# The three document classes FieldOracle serves. Every chunk stores one of these
# in its metadata, so a search can be limited to a single class.
Category = Literal["cultivation_guide", "policy", "farm_record"]
# Case 6: a document is current until a newer one replaces it, and then it is old. Search uses current by default.
Status = Literal["current", "old"]


def create_vector_store(settings: Settings) -> PineconeVectorStore:
    """Connects to the Pinecone index, creating it on first run.

    The index dimension must match the embedding model, so changing
    `EMBEDDING_MODEL` to one with a different size needs a new index.

    Args:
        settings: Application settings with the API keys and index details.

    Returns:
        A vector store that embeds text with OpenAI and stores it in Pinecone.
    """
    embeddings = OpenAIEmbeddings(
        model=settings.embedding_model,
        api_key=settings.openai_api_key,
    )

    pc = Pinecone(api_key=settings.pinecone_api_key.get_secret_value())
    if not pc.has_index(settings.pinecone_index):
        pc.create_index(
            name=settings.pinecone_index,
            dimension=settings.embedding_dimension,
            metric="cosine",
            spec=ServerlessSpec(cloud=settings.pinecone_cloud, region=settings.pinecone_region),
        )

    return PineconeVectorStore(index=pc.Index(settings.pinecone_index), embedding=embeddings)


def source_fields(doc: Document) -> dict:
    """The fields of a retrieved chunk that the API returns: where it came from, its status and its date.

    Chunks indexed before Case 6 have no status or date. They read as current with an empty date.
    """
    meta = doc.metadata
    return {
        "id": doc.id or "",
        "doc_id": meta.get("doc_id", ""),
        "source": meta["source"],
        "page": meta["page"],
        "category": meta["category"],
        "status": meta.get("status", "current"),
        "effective_from": meta.get("effective_from", ""),
        "text": doc.page_content,
        "rerank_score": meta.get("rerank_score"),
    }


def search_chunks(
    vector_store: VectorStore,
    query: str,
    k: int,
    category: Category | None = None,
    reranker: Reranker | None = None,
    status: Status | None = "current",
) -> list[tuple[Document, float]]:
    """Returns the chunks closest to a query.

    Without a reranker this is one vector search for k chunks. With one, it is
    two stages: the vector search fetches a longer shortlist, then the
    cross-encoder re-scores it and the best k are kept.

    Args:
        vector_store: The store to search.
        query: The text to search for.
        k: The number of chunks to return.
        category: If set, only chunks tagged with this category are searched.
        reranker: If set, re-scores the shortlist. Each returned chunk then
            carries a `rerank_score` in its metadata.
        status: Only search documents with this status. Current by default, so an old document never
            answers a question about today. None searches both.

    Returns:
        Up to k (document, similarity score) pairs, best match first.
    """
    search_filter = {key: value for key, value in {"category": category, "status": status}.items() if value} or None
    fetch_k = max(reranker.candidates, k) if reranker else k
    hits = vector_store.similarity_search_with_score(query, k=fetch_k, filter=search_filter)
    return rerank(reranker, query, hits, k)
