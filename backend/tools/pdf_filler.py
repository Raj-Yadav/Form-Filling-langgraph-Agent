"""Tool for filling PDF form fields."""

from typing import Any, Dict, List
from pydantic import BaseModel, Field
import fitz
from loguru import logger

from .base import BaseFormFillingTool


class PDFFillerInput(BaseModel):
    """Input schema for PDF filler."""
    pdf_path: str = Field(..., description="Path to the PDF file")
    field_updates: Dict[str, str] = Field(
        default_factory=dict, 
        description="Dictionary mapping field names to new values"
    )
    output_path: str = Field(..., description="Path to save the filled PDF")

    class Config:
        extra = "allow"

    @property
    def consolidated_updates(self) -> Dict[str, str]:
        """Merge field_updates with extra fields."""
        # Start with explicit field_updates
        updates = self.field_updates.copy()
        
        # Add any extra fields found in __dict__ that aren't part of the schema
        # Note: Pydantic v2 stores extra fields in __pydantic_extra__ or similar
        # For Pydantic v1 compatibility (often used with LangChain):
        if hasattr(self, "__fields__"):
             known_fields = set(self.__fields__.keys())
        else:
             known_fields = {"pdf_path", "field_updates", "output_path"}

        # Combine logic for v1/v2 to be safe
        data = self.dict() if hasattr(self, "dict") else self.model_dump()
        
        for k, v in data.items():
            if k not in known_fields and isinstance(v, (str, int, float, bool)):
                updates[k] = str(v)
                
        return updates


class PDFFormFiller(BaseFormFillingTool):
    """Fills PDF form fields with specified values."""
    
    name: str = "pdf_form_filler"
    description: str = (
        "Fills PDF form fields with specified values. "
        "Accepts a dictionary of field names to values and updates the PDF."
    )
    args_schema: type[BaseModel] = PDFFillerInput
    
    async def _arun(
        self, 
        pdf_path: str, 
        field_updates: Dict[str, str] = None,
        output_path: str = None,
        **kwargs
    ) -> Dict[str, Any]:
        """Fill PDF form fields."""
        try:
            # Handle defaults and merging kwargs
            if field_updates is None:
                field_updates = {}
            if output_path is None:
                 # Should be provided, but handle robustly
                 output_path = pdf_path.replace(".pdf", "_filled.pdf")
            
            # Merge kwargs into field_updates (handling flat args from LLM)
            for k, v in kwargs.items():
                if isinstance(v, (str, int, float, bool)):
                    field_updates[k] = str(v)

            logger.info(f"Starting PDF fill. Path: {pdf_path}, Output: {output_path}")
            logger.info(f"Field updates requested: {field_updates}")
            
            doc = fitz.open(pdf_path)
            filled_fields = []
            
            for page_num in range(len(doc)):
                page = doc[page_num]
                
                for widget in page.widgets():
                    if not widget.field_name:
                        continue
                        
                    pdf_field = widget.field_name
                    
                    # Fuzzy match logic
                    # 1. Exact match
                    match_key = None
                    if pdf_field in field_updates:
                        match_key = pdf_field
                    else:
                        # 2. Case-insensitive / limited normalization
                        # Create a localized map for this widget to check against updates
                        # We iterate updates to find a match for this widget
                        pdf_norm = pdf_field.lower().strip()
                        for update_key in field_updates:
                            if update_key.lower().strip() == pdf_norm:
                                match_key = update_key
                                break
                    
                    if match_key:
                        new_value = field_updates[match_key]
                        
                        try:
                            # Update field value
                            # Handle Checkboxes vs Text
                            if widget.field_type == fitz.PDF_WIDGET_TYPE_CHECKBOX:
                                # For checkboxes, we usually need to set the state
                                if str(new_value).lower() in ["true", "yes", "1", "checked"]:
                                    widget.field_value = True
                                else:
                                    widget.field_value = False # Explicitly set false if not true
                            else:
                                widget.field_value = str(new_value)
                                
                            widget.update() # Persist changes to the widget
                            
                            filled_fields.append({
                                "field": pdf_field,
                                "value": new_value,
                                "page": page_num
                            })
                        except Exception as inner_e:
                            logger.error(f"Failed to update widget '{pdf_field}': {inner_e}")
            
            # Save the filled PDF
            logger.info(f"Saving filled PDF to {output_path}")
            doc.save(output_path, garbage=4, deflate=True)
            doc.close()
            
            logger.info(f"Filled {len(filled_fields)} fields in {pdf_path}")
            
            return {
                "success": True,
                "filled_count": len(filled_fields),
                "filled_fields": filled_fields,
                "output_path": output_path
            }
            
        except Exception as e:
            logger.error(f"Error in PDF filler: {e}")
            return self._handle_error(e)
    
    def _run(
        self, 
        pdf_path: str, 
        field_updates: Dict[str, str] = None,
        output_path: str = None,
        **kwargs
    ) -> Dict[str, Any]:
        """Sync wrapper."""
        import asyncio
        return asyncio.run(self._arun(pdf_path, field_updates, output_path, **kwargs))
