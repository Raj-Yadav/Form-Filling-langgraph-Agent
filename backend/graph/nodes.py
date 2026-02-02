"""Graph nodes for the form filling agent."""

from typing import Dict, Any
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.messages import SystemMessage
from loguru import logger

from .state import AgentState
from ..config.settings import settings


# Initialize LLM (OpenAI)
llm = ChatOpenAI(
    model="gpt-4o",
    api_key=settings.openai_api_key,
    temperature=0,
)


async def analyze_pdf_node(state: AgentState) -> Dict[str, Any]:
    """
    Analyzes the uploaded PDF and extracts form fields.
    
    This is typically the first node executed after PDF upload.

    Args:
        state (AgentState): The current graph state.

    Returns:
        Dict[str, Any]: Updates for the state with extracted fields or errors.
    """
    logger.info(f"Analyzing PDF: {state['pdf_path']}")
    
    # Check if we already have fields (skip re-analysis to preserve data)
    if state.get("form_fields") and len(state["form_fields"]) > 0:
        logger.info("Form fields already present, skipping re-analysis")
        return {
            "current_operation": "idle"
        }
    
    from ..tools.pdf_analyzer import PDFFormAnalyzer
    
    analyzer = PDFFormAnalyzer()
    result = await analyzer._arun(state["pdf_path"])
    
    if result["success"]:
        return {
            "form_fields": result["fields"],
            "current_operation": "idle",
            "tool_results": state.get("tool_results", []) + [result]
        }
    else:
        return {
            "errors": state.get("errors", []) + [result["error"]],
            "current_operation": "idle"
        }


async def parse_context_node(state: AgentState) -> Dict[str, Any]:
    """
    Parses uploaded context files to extract relevant information.

    Args:
        state (AgentState): The current graph state.

    Returns:
        Dict[str, Any]: Updated state with parsed content.
    """
    logger.info(f"Parsing {len(state.get('context_files', []))} context files")
    
    from ..tools.document_parser import DocumentParser
    
    parser = DocumentParser(llama_cloud_api_key=settings.llama_cloud_api_key)
    parsed_contents = []
    
    for context_file in state.get("context_files", []):
        result = await parser._arun(
            file_path=context_file["path"],
            file_type=context_file["type"]
        )
        
        if result["success"]:
            parsed_contents.append({
                "filename": context_file["filename"],
                "content": result["content"],
                "path": context_file["path"],
                "type": context_file["type"]
            })
    
    return {
        "context_files": parsed_contents,
        "current_operation": "idle"
    }


async def agent_node(state: AgentState) -> Dict[str, Any]:
    """
    Decides actions based on user input and current state.

    Args:
        state (AgentState): The current graph state.

    Returns:
        Dict[str, Any]: The agent's response message.
    """
    logger.info("Agent node executing")
    
    # Build context-aware prompt
    system_prompt = _build_system_prompt(state)
    logger.info(f"System Prompt (truncated): {system_prompt[:200]}...")
    
    # Bind tools to LLM
    from ..tools import get_all_tools
    tools = get_all_tools(
        llama_cloud_api_key=settings.llama_cloud_api_key
    )
    
    llm_with_tools = llm.bind_tools(tools)
    
    # Create message list directly to avoid template parsing issues with JSON braces
    messages = [SystemMessage(content=system_prompt)] + state["messages"]
    
    # Invoke
    response = await llm_with_tools.ainvoke(messages)
    
    if hasattr(response, "tool_calls") and response.tool_calls:
        logger.info(f"Tool Calls: {response.tool_calls}")
    
    return {
        "messages": [response],
        "current_operation": "idle"
    }


async def tool_node(state: AgentState) -> Dict[str, Any]:
    """
    Executes tools requested by the agent.

    Args:
        state (AgentState): The current graph state.

    Returns:
        Dict[str, Any]: The results of the tool executions.
    """
    logger.info("Tool node executing")
    
    from langgraph.prebuilt import ToolNode
    from ..tools import get_all_tools
    
    tools = get_all_tools(
        llama_cloud_api_key=settings.llama_cloud_api_key
    )
    
    tool_executor = ToolNode(tools)
    
    # Execute tools
    result = await tool_executor.ainvoke(state)
    
    # helper to check if message is a tool message
    def is_tool_message(msg):
        if isinstance(msg, dict):
            return msg.get("type") == "tool"
        return getattr(msg, "type", None) == "tool"

    new_tool_results = [msg for msg in result["messages"] if is_tool_message(msg)]
    
    logger.info(f"Tool execution finished. Found {len(new_tool_results)} new tool results.")

    return {
        "messages": result["messages"],
        "tool_results": state.get("tool_results", []) + new_tool_results
    }


async def update_state_node(state: AgentState) -> Dict[str, Any]:
    """
    Updates the state based on tool execution results.

    Extracts filled field data and updates form_fields in the state
    based on the output of tools like form_data_extractor or pdf_filler.

    Args:
        state (AgentState): The current graph state.

    Returns:
        Dict[str, Any]: Updated form fields and PDF paths.
    """
    logger.info("Updating state based on tool results")
    
    # Iterate through tool results in reverse to find the latest operation
    tool_results = state.get("tool_results", [])
    
    updated_fields = state["form_fields"]
    filled_pdf_path = None
    
    import json
    
    for result in reversed(tool_results):
        # Handle both ToolMessage objects and dictionaries safely
        if isinstance(result, dict):
            result_name = result.get("name")
            content = result.get("content", "")
            artifact = result.get("artifact")
        else:
            result_name = getattr(result, "name", None)
            content = getattr(result, "content", "")
            artifact = getattr(result, "artifact", None)
        
        if result_name in ["pdf_form_filler", "form_data_extractor"]:
            
            try:
                # The tool output is likely a JSON string in 'content' or a dict in 'artifact'
                tool_output = artifact if artifact else (json.loads(content) if isinstance(content, str) else content)
                
                is_success = tool_output.get("success") if isinstance(tool_output, dict) else False
                
                if is_success:
                    extracted_data = tool_output.get("extracted_data")
                    filled_list = tool_output.get("filled_fields")
                    
                    if extracted_data:
                        # Direct k:v mapping from extractor
                        for key, value in extracted_data.items():
                            key_lower = key.lower().strip()
                            match_found = False
                            
                            # 1. Try exact match
                            for field in updated_fields:
                                if field["name"] == key:
                                    field["value"] = value
                                    match_found = True
                                    break
                                    
                            # 2. Try case-insensitive comparison
                            if not match_found:
                                for field in updated_fields:
                                    if field["name"].lower().strip() == key_lower:
                                        field["value"] = value
                                        match_found = True
                                        break
                                        
                            # 3. Try partial/containment
                            if not match_found:
                                for field in updated_fields:
                                    f_name = field["name"].lower().strip()
                                    if key_lower in f_name or f_name in key_lower:
                                        field["value"] = value
                                        match_found = True
                                        break
                                     
                    elif filled_list:
                         # List of dicts from filler
                         for filled_field in filled_list:
                            field_name = filled_field["field"]
                            new_value = filled_field["value"]
                            
                            for field in updated_fields:
                                if field["name"] == field_name:
                                    field["value"] = new_value
                                    break
                    
                    filled_pdf_path = tool_output.get("output_path") # Only for filler
                    
                    # We found the latest fill result, so we can stop looking
                    break
            except Exception as e:
                logger.error(f"Error parsing tool output: {e}")

    updates = {
        "form_fields": updated_fields,
        "current_operation": "idle"
    }
    
    if filled_pdf_path:
        updates["filled_pdf_path"] = filled_pdf_path
        
    return updates


async def finalize_node(state: AgentState) -> Dict[str, Any]:
    """
    Finalizes the workflow and prepares output.

    Args:
        state (AgentState): The current graph state.

    Returns:
        Dict[str, Any]: Final messages and operation status.
    """
    logger.info("Finalizing workflow")
    
    filled_pdf = state.get("filled_pdf_path")
    messages = state["messages"]
    
    additional_messages = []
    
    if filled_pdf:
        # Only add the success message if the agent hasn't already said it
        last_msg_content = messages[-1].content if messages else ""
        if "download" not in last_msg_content.lower():
             additional_messages.append({
                "role": "assistant",
                "content": "Form filling complete!"
            })
    
    return {
        "current_operation": "complete",
        "messages": messages + additional_messages
    }


def _build_system_prompt(state: AgentState) -> str:
    """
    Build dynamic system prompt based on current state.
    
    Includes PDF form fields and context file content in the prompt.
    """
    
    prompt = f"""You are an AI assistant that helps fill PDF forms based on user instructions.
    
    Target PDF Path: {state.get('pdf_path', 'unknown')}
    Output Path: {state.get('pdf_path', '').replace('.pdf', '_filled.pdf')}

Current Form Fields:
"""
    
    for field in state.get("form_fields", []):
        field_info = f"- {field['name']} (type: {field['type']}"
        if field.get("options"):
            field_info += f", options: {field['options']}"
        field_info += f", current value: '{field.get('value', '')}')\n"
        prompt += field_info
    
    if state.get("context_files"):
        prompt += "\n\nAvailable Context Information:\n"
        for ctx in state["context_files"]:
            prompt += f"\n=== {ctx['filename']} (Path: {ctx['path']}) ===\n{ctx['content'][:8000]}...\n"
    
    prompt += """
    
    Instructions:
    1. Analyze the user's request AND the "Available Context Information" above.
    2. Your GOAL is to map values from the User Request or Context Information into the "Current Form Fields".
    3. Use the 'form_data_extractor' tool to SAVE these values.
    4. Call 'form_data_extractor' with argument 'fields' which is a LIST of objects: [{"name": "Field Name", "value": "Value"}].
    5. EXAMPLE: extract_data(fields=[{"name": "Student Name", "value": "John Doe"}])
    6. EXECUTE 'form_data_extractor' IMMEDIATELY once you have identified matching fields from the context or user request.
    7. Do NOT ask for confirmation if the data is available in the context. Extract it.
    8. Do NOT provide a download link. The user will review the data in the UI first.
    
    Available Tools:
    - form_data_extractor: Extract and structure data for review (USE THIS to save data)
    - document_parser: Parse context files (Use this if context is not yet visible)
    """
    
    return prompt
