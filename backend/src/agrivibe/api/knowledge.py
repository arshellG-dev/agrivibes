from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile

from agrivibe.db.vectorstore import Category, Status
from agrivibe.dependencies import get_knowledge_service
from agrivibe.models.knowledge import IndexResponse, SearchRequest, SearchResponse
from agrivibe.service.knowledge import KnowledgeService

router = APIRouter(tags=["knowledge"])

Service = Annotated[KnowledgeService, Depends(get_knowledge_service)]


@router.post("/documents", status_code=201)
def index_document(
    file: UploadFile,
    category: Annotated[Category, Form()],
    service: Service,
    status: Annotated[Status, Form(description="current, or old when a newer document replaced this one.")] = "current",
    effective_from: Annotated[date | None, Form(description="The date it took effect, YYYY-MM-DD. Today if empty.")] = None,
) -> IndexResponse:
    """Upload a PDF with its status and date. It is split into chunks, embedded, and stored in Pinecone.

    Uploading the same PDF again updates its records instead of adding new ones.
    """
    filename = file.filename or ""
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Only PDF files can be indexed.")
    try:
        return service.index_pdf(filename, file.file.read(), category, status, effective_from)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/search")
def search(request: SearchRequest, service: Service) -> SearchResponse:
    """Vector search, then rerank. No chat model involved. Useful for checking what retrieval returns."""
    return service.search(request.query, request.k, request.category, request.rerank, request.status)
