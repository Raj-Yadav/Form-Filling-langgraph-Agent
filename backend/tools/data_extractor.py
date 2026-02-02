from typing import Dict, Any, List
from pydantic import BaseModel, Field
from langchain_core.tools import BaseTool


class FieldExtraction(BaseModel):
    name: str = Field(..., description="The exact name of the form field")
    value: str = Field(..., description="The value to fill")


class DataExtractorInput(BaseModel):
    """Input schema for data extraction."""
    fields: List[FieldExtraction] = Field(
        ..., 
        description="List of fields to extract and fill"
    )


class DataExtractorTool(BaseTool):
    """Tool for extracting and structuring form data without modification."""
    
    name: str = "form_data_extractor"
    description: str = "Extracts and structures data for form fields. Use this tool to save the user's provided information."
    args_schema: type[BaseModel] = DataExtractorInput

    def _run(self, fields: List[FieldExtraction]) -> Dict[str, Any]:
        """
        Sync execution for data extraction.

        Args:
            fields (List[FieldExtraction]): List of extracted fields.

        Returns:
            Dict[str, Any]: Structured extracted data.
        """
        from loguru import logger
        logger.info(f"DataExtractor CALL: fields={fields}")
        
        extracted_data = {}
        # Convert list to dict for structured access
        for f in fields:
            extracted_data[f.name] = f.value
                
        return {
            "success": True,
            "extracted_data": extracted_data,
            "message": f"Successfully extracted {len(extracted_data)} fields."
        }

    async def _arun(self, fields: List[FieldExtraction]) -> Dict[str, Any]:
        """
        Async execution wrapper.

        Args:
            fields (List[FieldExtraction]): List of extracted fields.

        Returns:
            Dict[str, Any]: Structured extracted data.
        """
        return self._run(fields)
