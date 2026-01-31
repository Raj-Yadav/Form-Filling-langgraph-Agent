"""Tools registry for LangGraph."""

from typing import List
from langchain.tools import BaseTool

from .pdf_analyzer import PDFFormAnalyzer
from .pdf_filler import PDFFormFiller
from .document_parser import DocumentParser


def get_all_tools(llama_cloud_api_key: str = "") -> List[BaseTool]:
    """
    Returns all available tools for the agent.
    
    Args:
        llama_cloud_api_key: API key for LlamaParse (optional)
    
    Returns:
        List of LangChain tools
    """
    tools = [
        PDFFormAnalyzer(),
        PDFFormFiller(),
        DocumentParser(llama_cloud_api_key=llama_cloud_api_key)
    ]
    
    return tools
