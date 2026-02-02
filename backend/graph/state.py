"""LangGraph state definition for form filling agent."""

from typing import TypedDict, List, Dict, Any, Annotated, Literal
from langgraph.graph import add_messages


class AgentState(TypedDict):
    """
    Global state for the form filling agent workflow.

    Maintains context including messages, PDF data, form fields, and session metadata.
    """
    
    # Conversation history (input/output messages)
    messages: Annotated[List[Dict], add_messages]
    
    # PDF paths
    pdf_path: str
    original_pdf_path: str
    filled_pdf_path: str
    
    # Form structure and data
    form_fields: List[Dict[str, Any]]
    
    # Uploaded context files
    context_files: List[Dict[str, str]]
    
    # Session identifier
    session_id: str
    
    # Current workflow status
    current_operation: Literal[
        "idle", "analyzing", "filling", "parsing_context", "complete"
    ]
    
    # Execution artifacts
    tool_results: List[Dict[str, Any]]
    extracted_info: Dict[str, Any]
    errors: List[str]
    
    # Timestamps
    created_at: str
    updated_at: str
