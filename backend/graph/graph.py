"""LangGraph workflow construction."""

from langgraph.graph import StateGraph, END
from loguru import logger

from .state import AgentState
from .nodes import (
    analyze_pdf_node,
    parse_context_node,
    agent_node,
    tool_node,
    update_state_node,
    finalize_node
)
from .routing import should_continue, should_parse_context


def create_form_filling_graph() -> StateGraph:
    """
    Constructs the LangGraph workflow for form filling.

    Returns:
        StateGraph: The compiled state graph for the agent.
    """
    workflow = StateGraph(AgentState)
    
    # Add nodes
    workflow.add_node("analyze_pdf", analyze_pdf_node)
    workflow.add_node("parse_context", parse_context_node)
    workflow.add_node("agent", agent_node)
    workflow.add_node("tools", tool_node)
    workflow.add_node("update_state", update_state_node)
    workflow.add_node("finalize", finalize_node)
    
    # Set entry point
    workflow.set_entry_point("analyze_pdf")
    
    # Add conditional edges
    workflow.add_conditional_edges(
        "analyze_pdf",
        should_parse_context,
        {
            "parse_context": "parse_context",
            "agent": "agent"
        }
    )
    
    workflow.add_edge("parse_context", "agent")
    
    workflow.add_conditional_edges(
        "agent",
        should_continue,
        {
            "tools": "tools",
            "update": "update_state",
            "end": "finalize"
        }
    )
    
    # Connect tool execution flow
    workflow.add_edge("tools", "update_state")
    workflow.add_edge("update_state", "agent")
    workflow.add_edge("finalize", END)
    
    logger.info("Form filling graph constructed")
    
    return workflow


def compile_graph():
    """
    Compile the graph for execution.

    Returns:
        CompiledGraph: The compiled application from the workflow.
    """
    workflow = create_form_filling_graph()
    app = workflow.compile()
    
    logger.info("Graph compiled successfully")
    return app
