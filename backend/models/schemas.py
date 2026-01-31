"""Pydantic models for request/response validation."""

from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from datetime import datetime


class SessionCreate(BaseModel):
    """Request model for creating a new session."""
    session_id: Optional[str] = None


class SessionResponse(BaseModel):
    """Response model for session creation."""
    session_id: str
    created_at: datetime


class PDFUploadResponse(BaseModel):
    """Response model for PDF upload."""
    success: bool
    message: str
    pdf_path: str
    field_count: int
    fields: List[Dict[str, Any]]


class ContextFileUpload(BaseModel):
    """Model for context file metadata."""
    filename: str
    file_type: str
    file_size: int


class MessageRequest(BaseModel):
    """Request model for sending a message to the agent."""
    session_id: str
    message: str
    context_files: Optional[List[str]] = Field(default_factory=list)


class MessageResponse(BaseModel):
    """Response model for agent messages."""
    session_id: str
    message: str
    form_fields: List[Dict[str, Any]]
    filled_pdf_path: Optional[str] = None
    status: str  # "processing", "complete", "error"


class StreamEvent(BaseModel):
    """Model for streaming events."""
    event_type: str  # "node", "edge", "tool", "message", "error"
    data: Dict[str, Any]
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class FormField(BaseModel):
    """Model for a PDF form field."""
    name: str
    type: str
    value: str
    page: int
    options: Optional[List[str]] = None
