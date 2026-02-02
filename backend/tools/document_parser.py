"""Tool for parsing context documents (PDF, DOCX, PPTX, images)."""

from typing import Any, Dict, Optional
from pydantic import BaseModel, Field
from loguru import logger

from .base import BaseFormFillingTool

# Conditional imports
try:
    from llama_parse import LlamaParse
    LLAMA_PARSE_AVAILABLE = True
except ImportError:
    LLAMA_PARSE_AVAILABLE = False

try:
    from docx import Document
except ImportError:
    Document = None

try:
    from pptx import Presentation
except ImportError:
    Presentation = None


class DocumentParserInput(BaseModel):
    """Input schema for document parser."""
    file_path: str = Field(..., description="Path to the document file")
    file_type: str = Field(..., description="File extension (pdf, docx, pptx)")


class DocumentParser(BaseFormFillingTool):
    """Parses various document formats to extract text content."""
    
    name: str = "document_parser"
    description: str = (
        "Parses PDF, DOCX, PPTX, and image files to extract text content. "
        "Used for context files that provide information for form filling."
    )
    args_schema: type[BaseModel] = DocumentParserInput
    
    llama_parser: Optional[Any] = None
    
    def __init__(self, llama_cloud_api_key: Optional[str] = None, **kwargs):
        super().__init__(**kwargs)
        
        if LLAMA_PARSE_AVAILABLE and llama_cloud_api_key:
            self.llama_parser = LlamaParse(api_key=llama_cloud_api_key)
            logger.info("LlamaParse initialized")
    
    async def _arun(self, file_path: str, file_type: str) -> Dict[str, Any]:
        """
        Parse document and extract text.

        Args:
            file_path (str): Path to the documents.
            file_type (str): Type of file (pdf, docx, pptx).

        Returns:
            Dict[str, Any]: Result containing extracted text.
        """
        try:
            file_type = file_type.lower().lstrip('.')
            
            if file_type == "pdf":
                text = await self._parse_pdf(file_path)
            elif file_type == "docx":
                text = await self._parse_docx(file_path)
            elif file_type == "pptx":
                text = await self._parse_pptx(file_path)
            elif file_type in ["jpg", "jpeg", "png"]:
                text = await self._parse_image(file_path)
            else:
                raise ValueError(f"Unsupported file type: {file_type}")
            
            logger.info(f"Parsed {file_path}: {len(text)} characters")
            
            return {
                "success": True,
                "file_path": file_path,
                "file_type": file_type,
                "content": text,
                "char_count": len(text)
            }
            
        except Exception as e:
            return self._handle_error(e)
    
    async def _parse_pdf(self, file_path: str) -> str:
        """Parse PDF using LlamaParse or fallback."""
        if self.llama_parser:
            documents = await self.llama_parser.aload_data(file_path)
            return "\n\n".join([doc.text for doc in documents])
        else:
            import fitz
            doc = fitz.open(file_path)
            text = "\n\n".join([page.get_text() for page in doc])
            doc.close()
            return text
    
    async def _parse_docx(self, file_path: str) -> str:
        """Parse DOCX file."""
        if Document is None:
            raise ImportError("python-docx not installed")
        
        doc = Document(file_path)
        paragraphs = [para.text for para in doc.paragraphs]
        return "\n".join(paragraphs)
    
    async def _parse_pptx(self, file_path: str) -> str:
        """Parse PPTX file."""
        if Presentation is None:
            raise ImportError("python-pptx not installed")
        
        prs = Presentation(file_path)
        text_runs = []
        
        for slide in prs.slides:
            for shape in slide.shapes:
                if hasattr(shape, "text"):
                    text_runs.append(shape.text)
        
        return "\n\n".join(text_runs)
    
    async def _parse_image(self, file_path: str) -> str:
        """Parse image (placeholder - requires OCR)."""
        logger.warning("Image parsing not fully implemented")
        return f"[Image content from {file_path} - OCR not configured]"
    
    def _run(self, file_path: str, file_type: str) -> Dict[str, Any]:
        """
        Sync wrapper for tool execution.

        Args:
            file_path (str): File path.
            file_type (str): File type.

        Returns:
            Dict[str, Any]: Execution result.
        """
        import asyncio
        return asyncio.run(self._arun(file_path, file_type))
