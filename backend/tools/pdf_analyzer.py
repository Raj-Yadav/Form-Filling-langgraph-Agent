"""Tool for analyzing PDF forms and extracting fields."""

from typing import Any, Dict
from pydantic import BaseModel, Field
import fitz  # PyMuPDF
from loguru import logger

from .base import BaseFormFillingTool


class PDFAnalyzerInput(BaseModel):
    """Input schema for PDF analyzer."""
    pdf_path: str = Field(..., description="Path to the PDF file")


class PDFFormAnalyzer(BaseFormFillingTool):
    """Analyzes PDF forms and extracts field information."""
    
    name: str = "pdf_form_analyzer"
    description: str = (
        "Analyzes a PDF form and extracts all fillable fields. "
        "Returns field names, types, current values, and metadata."
    )
    args_schema: type[BaseModel] = PDFAnalyzerInput
    
    async def _arun(self, pdf_path: str) -> Dict[str, Any]:
        """
        Extract form fields from PDF.

        Args:
            pdf_path (str): Path to the PDF file.

        Returns:
            Dict[str, Any]: Analysis result containing extracted fields.
        """
        try:
            doc = fitz.open(pdf_path)
            fields = []
            
            for page_num in range(len(doc)):
                page = doc[page_num]
                
                # Extract form fields
                for widget in page.widgets():
                    field_info = {
                        "name": widget.field_name,
                        "type": widget.field_type_string,
                        "value": widget.field_value or "",
                        "page": page_num,
                        "rect": list(widget.rect),
                        "flags": widget.field_flags,
                    }
                    
                    # Add choice options if applicable
                    if widget.field_type == fitz.PDF_WIDGET_TYPE_COMBOBOX:
                        field_info["options"] = widget.choice_values
                    
                    fields.append(field_info)
            
            doc.close()
            
            logger.info(f"Extracted {len(fields)} fields from {pdf_path}")
            
            return {
                "success": True,
                "field_count": len(fields),
                "fields": fields,
                "pdf_path": pdf_path
            }
            
        except Exception as e:
            return self._handle_error(e)
    
    def _run(self, pdf_path: str) -> Dict[str, Any]:
        """
        Sync wrapper for tool execution.

        Args:
            pdf_path (str): Path to the PDF file.

        Returns:
            Dict[str, Any]: Execution result.
        """
        import asyncio
        return asyncio.run(self._arun(pdf_path))
