"""Graph nodes for the form filling agent."""

from typing import Dict, Any
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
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
    """
    logger.info(f"Analyzing PDF: {state['pdf_path']}")
    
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
    Main agent node: LLM reasoning and tool selection.
    
    This node decides what actions to take based on user input
    and current state.
    """
    logger.info("Agent node executing")
    
    # Build context-aware prompt
    system_prompt = _build_system_prompt(state)
    logger.info(f"System Prompt (truncated): {system_prompt[:200]}...")
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        MessagesPlaceholder(variable_name="messages"),
    ])
    
    # Bind tools to LLM
    from ..tools import get_all_tools
    tools = get_all_tools(
        llama_cloud_api_key=settings.llama_cloud_api_key
    )
    
    llm_with_tools = llm.bind_tools(tools)
    
    # Create chain
    chain = prompt | llm_with_tools
    
    # Invoke
    response = await chain.ainvoke({
        "messages": state["messages"]
    })
    
    if hasattr(response, "tool_calls") and response.tool_calls:
        logger.info(f"Tool Calls: {response.tool_calls}")
    
    return {
        "messages": [response],
        "current_operation": "idle"
    }


async def tool_node(state: AgentState) -> Dict[str, Any]:
    """
    Executes tools requested by the agent.
    
    This node processes tool calls from the last agent message.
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
    if new_tool_results:
        logger.info(f"First result type: {type(new_tool_results[0])}")

    return {
        "messages": result["messages"],
        "tool_results": state.get("tool_results", []) + new_tool_results
    }


async def update_state_node(state: AgentState) -> Dict[str, Any]:
    """
    Updates the state based on tool execution results.
    
    Extracts filled field data and updates form_fields.
    """
    logger.info("Updating state based on tool results")
    
    # Iterate through tool results in reverse to find the latest PDF fill operation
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
            # Assume it's an object (ToolMessage)
            result_name = getattr(result, "name", None)
            content = getattr(result, "content", "")
            artifact = getattr(result, "artifact", None)
        
        logger.info(f"Checking result: name={result_name}, type={type(result)}")

        if result_name == "pdf_form_filler":
            logger.info(f"Found pdf_form_filler result: {str(content)[:100]}...")
            
            try:
                # The tool output is likely a JSON string in 'content' or a dict in 'artifact'
                tool_output = artifact if artifact else json.loads(content)
                
                if tool_output.get("success"):
                    # Update field values in state
                    for filled_field in tool_output.get("filled_fields", []):
                        field_name = filled_field["field"]
                        new_value = filled_field["value"]
                        
                        for field in updated_fields:
                            if field["name"] == field_name:
                                field["value"] = new_value
                                break
                    
                    filled_pdf_path = tool_output.get("output_path")
                    logger.info(f"Updated filled_pdf_path to: {filled_pdf_path}")
                    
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
    """
    logger.info("Finalizing workflow")
    
    # Check if we actually filled a PDF
    filled_pdf = state.get("filled_pdf_path")
    messages = state["messages"]
    
    # If the last message was a question (no tool call), we shouldn't say "Complete".
    # But usually, if we are here, 'should_continue' returned 'end'.
    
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
    """Build dynamic system prompt based on current state."""
    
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
            prompt += f"\n=== {ctx['filename']} (Path: {ctx['path']}) ===\n{ctx['content'][:500]}...\n"
    
    prompt += """
    
    Instructions:
    1. Analyze the user's request.
    2. Map user values to the closest matching Form Field names.
    3. The tool 'pdf_form_filler' has built-in fuzzy matching, so you don't need to be exact.
    4. EXECUTE the 'pdf_form_filler' tool IMMEDIATELY for any fields you can fill.
    5. DO NOT ask for confirmation. JUST DO IT.
    6. If a requested field (e.g., "Name") assumes a semantic match (e.g., "Student Name" or "Full Name"), fill it.
    7. Only ask questions if you truly cannot find any relevant field.
    8. Do NOT provide a download link in your final response. The user has a UI button for that.
    
    Available Tools:
    - pdf_form_filler: Fill PDF form fields (USE THIS)
    - document_parser: Parse context files
    """
    
    return prompt
