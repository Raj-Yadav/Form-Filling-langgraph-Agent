"""Streamlit frontend for form filling application."""

import streamlit as st
import requests
import json
from typing import Optional, List, Dict, Any, Union
from pathlib import Path
import time
import uuid

# Configuration
BACKEND_URL = "http://localhost:8000"

# --- State Management ---

class SessionState:
    """Helper to manage strictly typed session state."""
    
    @staticmethod
    def initialize():
        """
        Initialize default session state keys if missing.
        """
        default_state = {
            "session_id": None,
            "form_fields": [],
            "messages": [],
            "pdf_uploaded": False,
            "data_version": 0,  # Increments on backend updates to force widget refresh
            "processing": False
        }
        
        for key, value in default_state.items():
            if key not in st.session_state:
                st.session_state[key] = value

    @staticmethod
    def get(key: str, default=None):
        """
        Get value from session state.
        
        Args:
            key (str): State key.
            default: Default value if missing.
            
        Returns:
            Any: The state value.
        """
        return st.session_state.get(key, default)

    @staticmethod
    def update_form_fields(new_fields: List[Dict]):
        """
        Update form fields and increment version to force UI refresh.
        
        Args:
            new_fields (List[Dict]): List of field objects.
        """
        st.session_state.form_fields = new_fields
        st.session_state.data_version += 1
        
    @staticmethod
    def add_message(role: str, content: str, steps: List[Dict] = None):
        """
        Add a message to the session history.
        
        Args:
            role (str): Sender role (user/assistant).
            content (str): Message text.
            steps (List[Dict]): Optional execution steps/logs.
        """
        st.session_state.messages.append({
            "role": role,
            "content": content,
            "steps": steps
        })

# --- API Interaction ---

class BackendAPI:
    """Encapsulates all backend communication."""
    
    @staticmethod
    def create_session() -> Optional[str]:
        """
        Create a new session on the backend.
        
        Returns:
            Optional[str]: Session ID if successful.
        """
        try:
            response = requests.post(f"{BACKEND_URL}/sessions", json={}, timeout=5)
            response.raise_for_status()
            return response.json()["session_id"]
        except Exception as e:
            st.error(f"Failed to connect to backend: {e}")
            return None

    @staticmethod
    def get_state(session_id: str) -> Optional[Dict]:
        """
        Fetch current session state.
        
        Args:
            session_id (str): The session ID.
            
        Returns:
            Optional[Dict]: State dictionary or None.
        """
        try:
            response = requests.get(f"{BACKEND_URL}/sessions/{session_id}")
            response.raise_for_status()
            return response.json()
        except Exception as e:
            st.error(f"Failed to fetch state: {e}")
            return None

    @staticmethod
    def upload_pdf(session_id: str, pdf_file) -> Optional[Dict]:
        """
        Upload PDF form.
        
        Args:
            session_id (str): Session ID.
            pdf_file: File object.
            
        Returns:
            Optional[Dict]: Response with extraction results.
        """
        try:
            files = {"file": (pdf_file.name, pdf_file, "application/pdf")}
            response = requests.post(f"{BACKEND_URL}/sessions/{session_id}/upload-pdf", files=files)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            st.error(f"Upload failed: {e}")
            return None

    @staticmethod
    def upload_context(session_id: str, context_file) -> bool:
        """
        Upload context document.
        
        Args:
            session_id (str): Session ID.
            context_file: File object.
            
        Returns:
            bool: True if successful.
        """
        try:
            files = {"file": (context_file.name, context_file)}
            response = requests.post(f"{BACKEND_URL}/sessions/{session_id}/upload-context", files=files)
            response.raise_for_status()
            return True
        except Exception as e:
            st.error(f"Context upload failed: {e}")
            return False

    @staticmethod
    def generate_pdf(session_id: str, field_values: Dict) -> Optional[str]:
        """
        Trigger PDF generation.
        
        Args:
            session_id (str): Session ID.
            field_values (Dict): Confirmed field values.
            
        Returns:
            Optional[str]: Path to generated PDF.
        """
        try:
            response = requests.post(
                f"{BACKEND_URL}/sessions/{session_id}/generate-pdf",
                json={"field_values": field_values}
            )
            response.raise_for_status()
            data = response.json()
            if data.get("success"):
                return data.get("path")
            return None
        except Exception as e:
            st.error(f"Generation failed: {e}")
            return None
            
    @staticmethod
    def download_pdf(session_id: str) -> Optional[bytes]:
        """
        Download final PDF.
        
        Args:
            session_id (str): Session ID.
            
        Returns:
            Optional[bytes]: PDF file content.
        """
        try:
            response = requests.get(f"{BACKEND_URL}/sessions/{session_id}/download")
            response.raise_for_status()
            return response.content
        except Exception as e:
            st.error(f"Download failed: {e}")
            return None

    @staticmethod
    def stream_chat(session_id: str, message: str):
        """
        Stream chat response from backend (SSE).
        
        Args:
            session_id (str): Session ID.
            message (str): User message.
            
        Yields:
            Dict: Stream events.
        """
        payload = {"session_id": session_id, "message": message}
        try:
            with requests.post(f"{BACKEND_URL}/sessions/{session_id}/stream", json=payload, stream=True) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line:
                        line = line.decode('utf-8')
                        if line.startswith("data: "):
                            yield json.loads(line[6:])
        except Exception as e:
            yield {"event_type": "error", "data": {"error": str(e)}}

# --- UI Components ---

class Sidebar:
    """Manages the sidebar UI layout and instruction rendering."""
    
    def render(self):
        """Render sidebar elements."""
        with st.sidebar:
            st.header("📋 Instructions")
            st.markdown("""
            1. **Upload PDF**: Upload a fillable PDF form
            2. **Add Context** (Optional): Upload reference documents
            3. **Chat**: Tell the AI what to fill in the form
            4. **Download**: Get your filled PDF
            """)
            st.divider()
            
            if st.button("🔄 New Session", use_container_width=True):
                new_id = BackendAPI.create_session()
                if new_id:
                    st.session_state.session_id = new_id
                    st.session_state.form_fields = []
                    st.session_state.messages = []
                    st.session_state.pdf_uploaded = False
                    st.session_state.data_version = 0
                    st.success("New session started!")
                    time.sleep(1)
                    st.rerun()

            if st.session_state.session_id:
                st.caption(f"Session: `{st.session_state.session_id[:8]}...`")

class FormEditor:
    """Manages the form field review and editing interface."""
    
    def render(self):
        """Render the form fields editor."""
        st.subheader("📝 Review & Edit Form Data")
        
        if not st.session_state.form_fields:
            st.info("No fields detected yet. Upload a PDF first.")
            return

        st.caption("Verify and edit the extracted data below.")
        
        # Versioning forces widget refresh on backend state change
        version = st.session_state.data_version
        
        with st.expander("Form Fields", expanded=True):
            updated_fields = []
            
            for idx, field in enumerate(st.session_state.form_fields):
                col1, col2 = st.columns([1, 2])
                field_name = field['name']
                safe_key = f"f_{idx}_{field_name}_{version}"
                
                with col1:
                    st.markdown(f"**{field_name}**")
                    st.caption(f"Type: {field['type']}")
                
                with col2:
                    current_val = field.get('value', '')
                    if current_val is None:
                        current_val = ""
                        
                    # Handle Checkboxes
                    if field['type'] == 'Btn': 
                        is_checked = str(current_val).lower() in ['true', 'yes', 'on', '1', 'check']
                        new_val = st.checkbox(
                            "Checked", 
                            value=is_checked, 
                            key=safe_key
                        )
                        field['value'] = "Yes" if new_val else "Off"
                    # Handle Text
                    else:
                        new_val = st.text_input(
                            "Value",
                            value=str(current_val),
                            key=safe_key,
                            label_visibility="collapsed"
                        )
                        field['value'] = new_val
                
                updated_fields.append(field)
                st.divider()
            
            # Sync changes back to session state immediately
            st.session_state.form_fields = updated_fields

class ChatInterface:
    """Manages the chat history and input interface."""

    def render(self):
        """Render the chat UI."""
        st.subheader("💬 Chat with AI")
        
        # Display History
        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                if msg.get("steps"):
                    with st.status("Thinking Process", state="complete", expanded=False):
                        for step in msg["steps"]:
                            if step["type"] == "log":
                                st.write(step["content"])
                            elif step["type"] == "tool":
                                st.write(f"🛠️ Tool: `{step['name']}`")
                                with st.expander("Details"):
                                    st.json(step["details"])
                st.markdown(msg["content"])

        # Input
        if prompt := st.chat_input("Tell me what to fill...", disabled=not st.session_state.pdf_uploaded):
            
            # User Message
            SessionState.add_message("user", prompt)
            with st.chat_message("user"):
                st.markdown(prompt)
            
            # Assistant Response
            with st.chat_message("assistant"):
                self._handle_response(prompt)
                
    def _handle_response(self, prompt: str):
        """Handle the streaming response from the backend."""
        message_placeholder = st.empty()
        full_response = ""
        steps = []
        
        with st.status("Thinking...", expanded=True) as status:
            try:
                for event in BackendAPI.stream_chat(st.session_state.session_id, prompt):
                    event_type = event.get("event_type")
                    data = event.get("data", {})
                    
                    if event_type == "update":
                        self._process_graph_update(data, status, steps, message_placeholder)
                    elif event_type == "error":
                        status.update(label="Error", state="error")
                        st.error(data.get("error"))
                
                status.update(label="Complete", state="complete", expanded=False)
                
                SessionState.add_message("assistant", full_response or "Task complete.", steps)
                st.rerun()
                
            except Exception as e:
                status.update(label="Critical Error", state="error")
                st.error(str(e))

    def _process_graph_update(self, data, status, steps, placeholder):
        """
        Process LangGraph events and update UI.
        
        Args:
            data (Dict): Event data node.
            status: Status container.
            steps (List): Steps log.
            placeholder: Text placeholder.
        """
        for node_name, node_output in data.items():
            status.write(f"**Node**: `{node_name}`")
            
            # Handle Agent Message
            if node_name == "agent" and "messages" in node_output:
                messages = node_output["messages"]
                if messages:
                    content = messages[-1].get("content")
                    if content:
                        placeholder.markdown(content)
            
            # Handle Tools
            elif node_name == "tools":
                results = node_output.get("tool_results", [])
                for res in results:
                    t_name = res.get("name", "tool")
                    status.write(f"🛠️ Tool: `{t_name}`")
                    steps.append({"type": "tool", "name": t_name, "details": res})
                    
            # Handle State Update
            elif node_name == "update_state":
                if "form_fields" in node_output:
                    # Update local state and increment version
                    SessionState.update_form_fields(node_output["form_fields"])
                    status.write("✅ Form data updated from backend!")
                    steps.append({"type": "log", "content": "✅ Form data updated."})

# --- Main Application ---

def main():
    """Main application entry point."""
    st.set_page_config(page_title="AI Form Filler", page_icon="📄", layout="wide")
    
    SessionState.initialize()
    
    sidebar = Sidebar()
    sidebar.render()
    
    # Initialize Session
    if not st.session_state.session_id:
        new_id = BackendAPI.create_session()
        if new_id:
            st.session_state.session_id = new_id
        else:
            st.warning("⚠️ Backend unreachable. Is it running?")
            if st.button("Retry"): st.rerun()
            return

    # Layout
    col1, col2 = st.columns([1, 1])
    
    # Left Column: Upload & Edit
    with col1:
        st.subheader("📄 PDF Upload")
        pdf_file = st.file_uploader("Upload PDF Form", type=["pdf"])
        
        if pdf_file and not st.session_state.pdf_uploaded:
            with st.spinner("Analyzing..."):
                res = BackendAPI.upload_pdf(st.session_state.session_id, pdf_file)
                if res and res.get("success"):
                    SessionState.update_form_fields(res["fields"])
                    st.session_state.pdf_uploaded = True
                    st.success(f"Found {res.get('field_count')} fields!")
                    st.rerun()

        if st.session_state.pdf_uploaded:
            FormEditor().render()
            
            # Context Upload
            st.subheader("📎 Context")
            ctx_files = st.file_uploader("References", accept_multiple_files=True)
            if ctx_files:
                for f in ctx_files:
                    if st.button(f"Upload {f.name}", key=f.name):
                        if BackendAPI.upload_context(st.session_state.session_id, f):
                            st.success(f"Uploaded {f.name}")

            # Generate
            st.divider()
            if st.button("🚀 Generate PDF", type="primary"):
                with st.spinner("Generating..."):
                    values = {f["name"]: f["value"] for f in st.session_state.form_fields}
                    if BackendAPI.generate_pdf(st.session_state.session_id, values):
                        st.success("PDF Generated!")
                        data = BackendAPI.download_pdf(st.session_state.session_id)
                        if data:
                            st.download_button("📥 Download PDF", data, "filled.pdf", "application/pdf")

    # Right Column: Chat
    with col2:
        ChatInterface().render()

if __name__ == "__main__":
    main()
