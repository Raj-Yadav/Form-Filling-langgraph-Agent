"""Streamlit frontend for form filling application."""

import streamlit as st
import requests
import json
from typing import Optional, List, Dict, Any
from pathlib import Path
import time

# Configuration
BACKEND_URL = "http://localhost:8000"

# Page config
st.set_page_config(
    page_title="AI PDF Form Filler",
    page_icon="📄",
    layout="wide",
    initial_sidebar_state="expanded"
)


# Session state initialization
if "session_id" not in st.session_state:
    st.session_state.session_id = None
if "form_fields" not in st.session_state:
    st.session_state.form_fields = []
if "messages" not in st.session_state:
    st.session_state.messages = []
if "pdf_uploaded" not in st.session_state:
    st.session_state.pdf_uploaded = False


def create_session() -> str:
    """Create a new backend session."""
    try:
        response = requests.post(f"{BACKEND_URL}/sessions", json={})
        response.raise_for_status()
        return response.json()["session_id"]
    except Exception as e:
        st.error(f"Failed to connect to backend: {e}")
        return None


def upload_pdf(session_id: str, pdf_file) -> Dict[str, Any]:
    """Upload PDF to backend."""
    files = {"file": (pdf_file.name, pdf_file, "application/pdf")}
    response = requests.post(
        f"{BACKEND_URL}/sessions/{session_id}/upload-pdf",
        files=files
    )
    response.raise_for_status()
    return response.json()


def upload_context_file(session_id: str, context_file):
    """Upload context file to backend."""
    files = {"file": (context_file.name, context_file)}
    response = requests.post(
        f"{BACKEND_URL}/sessions/{session_id}/upload-context",
        files=files
    )
    response.raise_for_status()
    return response.json()


def stream_message(session_id: str, message: str):
    """Stream message to agent and yield events."""
    payload = {
        "session_id": session_id,
        "message": message
    }
    
    with requests.post(
        f"{BACKEND_URL}/sessions/{session_id}/stream",
        json=payload,
        stream=True
    ) as response:
        response.raise_for_status()
        
        for line in response.iter_lines():
            if line:
                line = line.decode('utf-8')
                if line.startswith("data: "):
                    data_str = line[6:]
                    try:
                        yield json.loads(data_str)
                    except json.JSONDecodeError:
                        continue


def download_filled_pdf(session_id: str) -> bytes:
    """Download filled PDF."""
    response = requests.get(f"{BACKEND_URL}/sessions/{session_id}/download")
    response.raise_for_status()
    return response.content


# Main UI
st.title("🤖 AI-Powered PDF Form Filler")
st.markdown("Fill PDF forms using natural language instructions")

# Sidebar
with st.sidebar:
    st.header("📋 Instructions")
    st.markdown("""
    1. **Upload PDF**: Upload a fillable PDF form
    2. **Add Context** (Optional): Upload reference documents
    3. **Chat**: Tell the AI what to fill in the form
    4. **Download**: Get your filled PDF
    """)
    
    st.divider()
    
    # Session management
    if st.button("🔄 New Session"):
        new_id = create_session()
        if new_id:
            st.session_state.session_id = new_id
            st.session_state.form_fields = []
            st.session_state.messages = []
            st.session_state.pdf_uploaded = False
            st.success(f"Session created: {st.session_state.session_id[:8]}...")
    
    if st.session_state.session_id:
        st.info(f"Session: `{st.session_state.session_id[:8]}...`")


# Initialize session if needed
if not st.session_state.session_id:
    new_id = create_session()
    if new_id:
        st.session_state.session_id = new_id
        st.success("✅ Session initialized!")
    else:
        st.warning("⚠️ Backend not available. Please ensure the server is running.")


# Main content area
if st.session_state.session_id:
    col1, col2 = st.columns([1, 1])
    
    with col1:
        st.subheader("📄 PDF Upload")
        
        pdf_file = st.file_uploader(
            "Upload PDF Form",
            type=["pdf"],
            help="Upload a fillable PDF form"
        )
        
        if pdf_file and not st.session_state.pdf_uploaded:
            with st.spinner("Analyzing PDF..."):
                try:
                    result = upload_pdf(st.session_state.session_id, pdf_file)
                    st.session_state.form_fields = result["fields"]
                    st.session_state.pdf_uploaded = True
                    st.success(f"✅ Found {result['field_count']} form fields!")
                except Exception as e:
                    st.error(f"Error uploading PDF: {e}")
        
        # Display form fields
        if st.session_state.form_fields:
            st.subheader("📝 Form Fields")
            
            with st.expander("View All Fields", expanded=False):
                for field in st.session_state.form_fields:
                    st.markdown(f"**{field['name']}** ({field['type']})")
                    st.caption(f"Current value: `{field.get('value', '(empty)')}`")
                    st.divider()
        
        # Context files upload
        st.subheader("📎 Context Files (Optional)")
        context_files = st.file_uploader(
            "Upload reference documents",
            type=["pdf", "docx", "pptx", "jpg", "png"],
            accept_multiple_files=True,
            help="Upload documents to extract information from"
        )
        
        if context_files:
            for ctx_file in context_files:
                if st.button(f"Upload {ctx_file.name}", key=f"upload_{ctx_file.name}"):
                    with st.spinner(f"Uploading {ctx_file.name}..."):
                        try:
                            upload_context_file(st.session_state.session_id, ctx_file)
                            st.success(f"✅ Uploaded {ctx_file.name}")
                        except Exception as e:
                            st.error(f"Error: {e}")
    
    
    with col2:
        st.subheader("💬 Chat with AI")
        
        # Chat container
        chat_container = st.container()
        
        with chat_container:
            # Display messages
            for msg in st.session_state.messages:
                with st.chat_message(msg["role"]):
                    # Show thinking process if available
                    if "steps" in msg and msg["steps"]:
                        with st.status("Thinking Process", state="complete", expanded=False):
                            for step in msg["steps"]:
                                if step["type"] == "log":
                                    st.write(step["content"])
                                elif step["type"] == "tool":
                                    st.write(f"🛠️ Tool executed: `{step['name']}`")
                                    with st.expander(f"Details: {step['name']}"):
                                        st.json(step["details"])
                    
                    st.markdown(msg["content"])
        
        # Chat input
        if prompt := st.chat_input(
            "Tell me what to fill in the form...",
            disabled=not st.session_state.pdf_uploaded
        ):
            # Add user message
            st.session_state.messages.append({"role": "user", "content": prompt})
            
            with st.chat_message("user"):
                st.markdown(prompt)
            
            # Get AI response
            with st.chat_message("assistant"):
                message_placeholder = st.empty()
                full_response = ""
                steps = []
                
                with st.status("Thinking...", expanded=True) as status:
                    try:
                        for event in stream_message(st.session_state.session_id, prompt):
                            event_type = event.get("event_type")
                            data = event.get("data", {})
                            
                            if event_type == "update":
                                # Handle graph updates
                                for node_name, node_output in data.items():
                                    status.write(f"**Node**: `{node_name}`")
                                    steps.append({"type": "log", "content": f"**Node**: `{node_name}`"})
                                    
                                    if node_name == "agent":
                                        # Extract message content if available
                                        messages = node_output.get("messages", [])
                                        if messages:
                                            last_msg = messages[-1]
                                            content = last_msg.get("content", "")
                                            if content:
                                                full_response = content
                                                message_placeholder.markdown(full_response)
                                                
                                    elif node_name == "tools":
                                        tool_results = node_output.get("tool_results", [])
                                        for res in tool_results:
                                            tool_name = res.get('name', 'Unknown')
                                            label = f"🛠️ Tool executed: `{tool_name}`"
                                            status.write(label)
                                            with st.expander(f"Details: {tool_name}"):
                                                st.json(res)
                                            
                                            steps.append({
                                                "type": "tool", 
                                                "name": tool_name,
                                                "details": res
                                            })

                                            # Update form fields directly from tool output if available
                                            # This ensures UI updates even if update_state node is skipped
                                            if tool_name == "pdf_form_filler":
                                                try:
                                                    # Content might be a string JSON or already a dict/artifact
                                                    content = res.get("content", "")
                                                    artifact = res.get("artifact")
                                                    
                                                    tool_output = artifact if artifact else (json.loads(content) if isinstance(content, str) else content)
                                                    
                                                    # DEBUG LOGGING
                                                    # status.write(f"Debug: Tool output keys: {tool_output.keys() if isinstance(tool_output, dict) else 'Not dict'}")
                                                    
                                                    if isinstance(tool_output, dict) and tool_output.get("success"):
                                                        filled = tool_output.get("filled_fields", [])
                                                        status.write(f"🔍 Found {len(filled)} filled fields in response")
                                                        
                                                        if filled:
                                                            # Update local session state fields
                                                            current_fields = st.session_state.form_fields
                                                            updated_count = 0
                                                            
                                                            for filled_item in filled:
                                                                fname = filled_item["field"]
                                                                fval = filled_item["value"]
                                                                
                                                                for field in current_fields:
                                                                    if field["name"] == fname:
                                                                        field["value"] = fval
                                                                        updated_count += 1
                                                                        break
                                                            
                                                            st.session_state.form_fields = current_fields
                                                            status.write(f"✅ Updated {updated_count} fields in session state")
                                                except Exception as e:
                                                    status.write(f"⚠️ Error parsing tool output: {e}")
                                                    pass
                                            
                                    elif node_name == "analyze_pdf":
                                        msg = "📄 Analyzed PDF form fields"
                                        status.write(msg)
                                        steps.append({"type": "log", "content": msg})
                                        
                                    elif node_name == "update_state":
                                        msg = "💾 Updating session state"
                                        status.write(msg)
                                        steps.append({"type": "log", "content": msg})
                                        
                                        if "form_fields" in node_output:
                                            st.session_state.form_fields = node_output["form_fields"]
                                            msg2 = "✅ Form data updated"
                                            status.write(msg2)
                                            steps.append({"type": "log", "content": msg2})
                                            
                                        if "filled_pdf_path" in node_output:
                                            msg3 = "✅ PDF Fill Completed!"
                                            status.write(msg3)
                                            steps.append({"type": "log", "content": msg3})
                                            
                            elif event_type == "error":
                                status.update(label="Error", state="error", expanded=True)
                                st.error(data.get("error"))
                                steps.append({"type": "log", "content": f"❌ Error: {data.get('error')}"})
                                
                        status.update(label="Complete", state="complete", expanded=False)
                        
                        # Add assistant message to history with steps
                        st.session_state.messages.append({
                            "role": "assistant",
                            "content": full_response or "Task processing complete.",
                            "steps": steps
                        })
                        
                        # Refresh form fields (handled by next rerun or separate call if needed)
                         # We might want to fetch the final state separately if not fully in stream
                        
                    except Exception as e:
                        status.update(label="Error", state="error")
                        st.error(f"Error: {e}")
            
            # Rerun to update chat
            st.rerun()
    
    
    # Download section
    if st.session_state.pdf_uploaded and st.session_state.form_fields:
        st.divider()
        st.subheader("⬇️ Download Filled PDF")
        
        col_download1, col_download2 = st.columns([3, 1])
        
        with col_download1:
            st.info("Request form filling to generate the final PDF")
            
            with st.expander("🔍 Verify Filled Data (JSON)"):
                st.json(st.session_state.form_fields)
        
        with col_download2:
            if st.button("📥 Download PDF", type="primary"):
                try:
                    pdf_bytes = download_filled_pdf(st.session_state.session_id)
                    st.download_button(
                        label="💾 Save PDF",
                        data=pdf_bytes,
                        file_name="filled_form.pdf",
                        mime="application/pdf"
                    )
                except Exception as e:
                    st.error(f"Error downloading PDF: {str(e)}")




else:
    st.info("👋 Welcome! The application is ready to connect.")
    st.error("❌ No active session detected. The backend might be unreachable.")
    
    col_retry, _ = st.columns([1, 3])
    with col_retry:
        if st.button("🔄 Retry Connection", type="primary"):
            st.rerun()
            
# Footer
st.divider()
st.caption("Powered by LangGraph, LangChain, and OpenAI")
