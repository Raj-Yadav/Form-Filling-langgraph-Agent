"""Tools registry for LangGraph."""

from typing import List, Any
from langchain.tools import BaseTool

from .pdf_analyzer import PDFFormAnalyzer
from .pdf_filler import PDFFormFiller
from .document_parser import DocumentParser
from .data_extractor import DataExtractorTool


def get_all_tools(llama_cloud_api_key: str = None) -> List[Any]:
    """Get all available tools."""
    tools = [
        PDFFormAnalyzer(),
        PDFFormFiller(),
        DataExtractorTool()
    ]
    
    if llama_cloud_api_key:
        tools.append(DocumentParser(llama_cloud_api_key=llama_cloud_api_key))
        
    return tools
