"""LangGraph state definition for form filling agent."""

from typing import TypedDict, List, Dict, Any, Annotated, Literal
from langgraph.graph import add_messages


class AgentState(TypedDict):
    """
    Global state for the form filling agent workflow.
    
    This state is passed between all nodes in the graph and maintains
    the complete context of the form filling session.
    """
    
    # Conversation
    messages: Annotated[List[Dict], add_messages]
    
    # PDF Form Data
    pdf_path: str
    original_pdf_path: str
    filled_pdf_path: str
    form_fields: List[Dict[str, Any]]  # [{name, type, value, page, ...}]
    
    # Context Files
    context_files: List[Dict[str, str]]  # [{filename, content}]
    
    # Session
    session_id: str
    
    # Execution Tracking
    current_operation: Literal[
        "idle", "analyzing", "filling", "parsing_context", "complete"
    ]
    
    # Tool Results
    tool_results: List[Dict[str, Any]]
    
    # Intermediate Data
    extracted_info: Dict[str, Any]  # Key-value pairs extracted from context
    
    # Error Handling
    errors: List[str]
    
    # Metadata
    created_at: str
    updated_at: str
