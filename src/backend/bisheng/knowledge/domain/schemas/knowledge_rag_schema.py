from typing import Optional

from pydantic import BaseModel, Field


class Metadata(BaseModel):
    """ Metadata model for knowledge retrieval-augmented generation (RAG) documents."""
    document_id: Optional[int] = Field(default=None, description="Document ID")
    document_name: Optional[str] = Field(default=None, description="Document Name")
    abstract: Optional[str] = Field(default=None, description="Abstract of the document")
    chunk_index: Optional[int] = Field(default=None, description="Chunk Index")
    bbox: Optional[str] = Field(default=None, description="Bounding Box information")
    page: Optional[int] = Field(default=None, description="Page number")
    source_start: Optional[int] = Field(default=None, description="Start offset in source text")
    source_end: Optional[int] = Field(default=None, description="End offset in source text")
    overlap_context: Optional[str] = Field(default=None, description="Previous context for semantic continuity")
    doc_title: Optional[str] = Field(default=None, description="Document title")
    sub_document: Optional[str] = Field(default=None, description="Sub-document or appendix name")
    section_path: Optional[str] = Field(default=None, description="Structured section path")
    chunk_type: Optional[str] = Field(default=None, description="Chunk type")
    page_start: Optional[int] = Field(default=None, description="Start page")
    page_end: Optional[int] = Field(default=None, description="End page")
    table_name: Optional[str] = Field(default=None, description="Table name")
    row_range: Optional[str] = Field(default=None, description="Table row range")
    quality_flags: Optional[str] = Field(default=None, description="Chunk quality flags")
    quality_score: Optional[int] = Field(default=None, description="Chunk quality score")
    parent_start: Optional[int] = Field(default=None, description="Parent structure start offset")
    parent_end: Optional[int] = Field(default=None, description="Parent structure end offset")
    knowledge_id: Optional[int] = Field(default=None, description="Knowledge ID")
    upload_time: Optional[int] = Field(default=None, description="Upload timestamp")
    update_time: Optional[int] = Field(default=None, description="Update timestamp")
    uploader: Optional[str] = Field(default=None, description="Uploader's name")
    updater: Optional[str] = Field(default=None, description="Updater's name")
    user_metadata: Optional[dict] = Field(default=None, description="User-defined metadata")
