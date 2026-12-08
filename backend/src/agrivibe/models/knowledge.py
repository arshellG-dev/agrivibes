"""Bodies for POST /documents and POST /search."""

from pydantic import BaseModel, Field

from agrivibe.db.vectorstore import Category, Status


class IndexResponse(BaseModel):
    """The result of indexing one PDF."""

    doc_id: str
    filename: str
    category: Category
    status: Status
    effective_from: str = Field(description="The date the document took effect, as YYYY-MM-DD.")
    pages: int
    chunks: int


class SearchRequest(BaseModel):
    """A search, optionally limited to one category and optionally reranked."""

    query: str = Field(min_length=1)
    category: Category | None = None
    status: Status | None = Field(
        default="current",
        description="Which documents to search: current (the default), old, or null for both.",
    )
    k: int = Field(default=4, ge=1, le=20)
    rerank: bool = Field(
        default=True, description="Re-score the vector hits with the cross-encoder. False keeps vector order."
    )


class Source(BaseModel):
    """A retrieved chunk and where it came from."""

    id: str
    source: str
    page: int
    category: Category
    text: str
    doc_id: str = Field(default="", description="The document this chunk belongs to. The chunk id starts with it.")
    status: Status = Field(default="current", description="current, or old when a newer document replaced it.")
    effective_from: str = Field(default="", description="The date the document took effect, YYYY-MM-DD.")
    rerank_score: float | None = Field(
        default=None, description="The cross-encoder's score for this chunk. None when reranking is off."
    )


class SearchHit(Source):
    """A search result: a chunk plus its similarity score and, if reranked, its rerank score."""

    score: float = Field(description="The vector similarity score from the first stage.")


class SearchResponse(BaseModel):
    """The hits of a search, best match first."""

    hits: list[SearchHit]
