"""Conditional edge functions for graph routing."""

from typing import Literal
from loguru import logger
from .state import AgentState


def should_continue(state: AgentState) -> Literal["tools", "update", "end"]:
    """
    Determines the next step based on the agent's last message.

    Args:
        state (AgentState): The current graph state.

    Returns:
        Literal["tools", "update", "end"]: The next node to execute.
    """
    messages = state.get("messages", [])
    
    if not messages:
        logger.warning("No messages in state")
        return "end"
    
    last_message = messages[-1]
    
    # Check if agent wants to use tools
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        logger.info(f"Routing to tools: {len(last_message.tool_calls)} tool calls")
        return "tools"
    
    # Check if operation is complete
    if state.get("current_operation") == "complete":
        logger.info("Workflow complete, routing to end")
        return "end"
    
    # Default to ending the turn
    return "end"


def should_parse_context(state: AgentState) -> Literal["parse_context", "agent"]:
    """
    Determines if context files need parsing.

    Args:
        state (AgentState): The current graph state.

    Returns:
        Literal["parse_context", "agent"]: The next node to execute.
    """
    context_files = state.get("context_files", [])
    
    # Check if any context files haven't been parsed
    unparsed = [f for f in context_files if "content" not in f or not f["content"]]
    
    if unparsed:
        return "parse_context"
    
    return "agent"
