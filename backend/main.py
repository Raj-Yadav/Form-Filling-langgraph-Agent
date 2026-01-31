"""FastAPI backend for form filling application."""

import uuid
from typing import AsyncGenerator
from datetime import datetime
from pathlib import Path

# Use PyMuPDF to analyze PDF
import fitz

from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks, Request
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
import aiofiles
from loguru import logger

from .graph.graph import compile_graph
from .graph.state import AgentState
from .models.schemas import (
    SessionCreate,
    SessionResponse,
    PDFUploadResponse,
    MessageRequest,
    MessageResponse,
    StreamEvent
)
from .services.session_manager import SessionManager
from .config.settings import settings


# Initialize FastAPI
app = FastAPI(
    title="Form Filling API",
    description="AI-powered PDF form filling service",
    version="2.0.0"
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global instances
session_manager = SessionManager()
# Compile graph once at startup
graph = compile_graph()


@app.on_event("startup")
async def startup_event():
    """Initialize services on startup."""
    await session_manager.initialize()
    logger.info("FastAPI backend started")


@app.post("/sessions", response_model=SessionResponse)
async def create_session(request: SessionCreate):
    """Create a new form filling session."""
    session_id = request.session_id or str(uuid.uuid4())
    
    initial_state = {
        "messages": [],
        "pdf_path": "",
        "original_pdf_path": "",
        "filled_pdf_path": "",
        "form_fields": [],
        "context_files": [],
        "session_id": session_id,
        "current_operation": "idle",
        "tool_results": [],
        "extracted_info": {},
        "errors": [],
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat()
    }
    
    await session_manager.create_session(session_id, initial_state)
    
    return SessionResponse(
        session_id=session_id,
        created_at=datetime.utcnow()
    )


@app.post("/sessions/{session_id}/upload-pdf", response_model=PDFUploadResponse)
async def upload_pdf(session_id: str, file: UploadFile = File(...)):
    """Upload a PDF form for processing."""
    # Validate session
    state = await session_manager.get_session(session_id)
    if not state:
        raise HTTPException(status_code=404, detail="Session not found")
    
    # Validate file type
    if not file.filename.lower().endswith('.pdf'):
        raise HTTPException(status_code=400, detail="Only PDF files allowed")
    
    # Save file
    file_path = settings.upload_dir / f"{session_id}_original.pdf"
    async with aiofiles.open(file_path, 'wb') as f:
        content = await file.read()
        await f.write(content)
    
    logger.info(f"Uploaded PDF: {file_path}")
    
    # Analyze PDF
    # We can invoke the 'analyze_pdf' node directly or replicated logic.
    # But since nodes return a dict update, let's use the tool directly for simplicity in this endpoint
    # OR invoke the graph starting at analyze_pdf?
    # The graph is designed to start at analyze_pdf.
    
    from .tools.pdf_analyzer import PDFFormAnalyzer
    analyzer = PDFFormAnalyzer()
    # Note: _arun is async
    result = await analyzer._arun(str(file_path))
    
    if not result.get("success"):
        raise HTTPException(status_code=500, detail=result.get("error", "Failed to analyze PDF"))

    # Update state
    state["pdf_path"] = str(file_path)
    state["original_pdf_path"] = str(file_path)
    state["form_fields"] = result["fields"]
    
    await session_manager.update_session(session_id, state)
    
    return PDFUploadResponse(
        success=True,
        message="PDF uploaded and analyzed successfully",
        pdf_path=str(file_path),
        field_count=len(state["form_fields"]),
        fields=state["form_fields"]
    )


@app.post("/sessions/{session_id}/upload-context")
async def upload_context_file(session_id: str, file: UploadFile = File(...)):
    """Upload a context file (PDF, DOCX, PPTX, image)."""
    state = await session_manager.get_session(session_id)
    if not state:
        raise HTTPException(status_code=404, detail="Session not found")
    
    # Check file limit
    if len(state.get("context_files", [])) >= settings.max_context_files:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum {settings.max_context_files} context files allowed"
        )
    
    # Save file
    file_ext = Path(file.filename).suffix
    file_path = settings.upload_dir / f"{session_id}_context_{uuid.uuid4()}{file_ext}"
    
    async with aiofiles.open(file_path, 'wb') as f:
        content = await file.read()
        await f.write(content)
    
    # Add to state (unparsed)
    # Ensure context_files list exists
    if "context_files" not in state:
        state["context_files"] = []
        
    state["context_files"].append({
        "filename": file.filename,
        "path": str(file_path),
        "type": file_ext.lstrip('.')
    })
    
    await session_manager.update_session(session_id, state)
    
    logger.info(f"Uploaded context file: {file_path}")
    
    return {"success": True, "filename": file.filename}


@app.post("/sessions/{session_id}/invoke", response_model=MessageResponse)
async def invoke_agent(request: MessageRequest):
    """Invoke the agent with a user message (non-streaming)."""
    state = await session_manager.get_session(request.session_id)
    if not state:
        raise HTTPException(status_code=404, detail="Session not found")
    
    # Add user message
    state["messages"].append({
        "role": "user",
        "content": request.message
    })
    
    # To run the graph, we need to pass the state.
    # Note: invoke returns the final state.
    result = await graph.ainvoke(state)
    
    # Update session with final state
    await session_manager.update_session(request.session_id, result)
    
    # Extract last message
    last_message = ""
    if result["messages"]:
        last_msg = result["messages"][-1]
        # Handle dict or object
        if hasattr(last_msg, "content"):
            last_message = last_msg.content
        elif isinstance(last_msg, dict):
            last_message = last_msg.get("content", "")
    
    return MessageResponse(
        session_id=request.session_id,
        message=last_message,
        form_fields=result.get("form_fields", []),
        filled_pdf_path=result.get("filled_pdf_path"),
        status="complete" if result.get("current_operation") == "complete" else "processing"
    )


@app.post("/sessions/{session_id}/stream")
async def stream_agent(request: MessageRequest):
    """Stream agent execution with real-time updates (SSE)."""
    
    async def event_generator() -> AsyncGenerator[str, None]:
        """Generate Server-Sent Events."""
        state = await session_manager.get_session(request.session_id)
        if not state:
            yield f"data: {{'error': 'Session not found'}}\n\n"
            return
        
        # Add user message
        state["messages"].append({
            "role": "user",
            "content": request.message
        })
        
        try:
            from langchain_core.messages import convert_to_messages, ToolMessage, BaseMessage
            
            # Rehydrate messages and tool_results to objects to ensure graph compatibility
            if state.get("messages"):
                state["messages"] = convert_to_messages(state["messages"])
                
            if state.get("tool_results"):
                rehydrated_results = []
                for res in state["tool_results"]:
                    if isinstance(res, dict):
                        # Construct ToolMessage from dict
                        # ToolMessage requires content, tool_call_id
                        # If we stored it as a dict, we need to map keys back
                        tool_id = res.get("tool_call_id", res.get("id", "unknown")) 
                        # Artifact might be in there
                        msg = ToolMessage(
                            content=res.get("content", ""),
                            tool_call_id=tool_id,
                            name=res.get("name"),
                            artifact=res.get("artifact")
                        )
                        rehydrated_results.append(msg)
                    elif isinstance(res, ToolMessage) or hasattr(res, "content"):
                         rehydrated_results.append(res)
                state["tool_results"] = rehydrated_results

            # Stream graph execution
            async for event in graph.astream(state, stream_mode="updates"):
                # event is a dict where key is node name and value is the output of that node
                
                # Update local state with the outputs so we can persist it later
                for node_name, output in event.items():
                    if node_name == "agent":
                        if "messages" in output:
                            # Convert to objects for state
                            msgs = output["messages"]
                            state["messages"].extend(msgs)
                            # Convert to dicts for JSON serialization in StreamEvent
                            output["messages"] = [m.model_dump() if hasattr(m, "model_dump") else m.dict() if hasattr(m, "dict") else m for m in msgs]
                    
                    elif node_name == "tools":
                        if "tool_results" in output:
                            state["tool_results"] = output["tool_results"]
                            
                            # Fallback: Check for PDF filler success directly here 
                            # because routing might skip update_state_node
                            import json
                            results = output["tool_results"]
                            latest_pdf_path = None
                            
                            for res in reversed(results):
                                # Check if this result is from pdf_filler
                                res_name = res.get("name") if isinstance(res, dict) else getattr(res, "name", None)
                                
                                if res_name == "pdf_form_filler":
                                    content = res.get("content", "") if isinstance(res, dict) else getattr(res, "content", "")
                                    artifact = res.get("artifact") if isinstance(res, dict) else getattr(res, "artifact", None)
                                    
                                    try:
                                        tool_output = artifact if artifact else json.loads(content)
                                        if tool_output.get("success"):
                                            latest_pdf_path = tool_output.get("output_path")
                                            
                                            # Also update form fields if available
                                            if tool_output.get("filled_fields") and "form_fields" in state:
                                                 current_fields = state["form_fields"]
                                                 for filled in tool_output["filled_fields"]:
                                                     fname = filled["field"]
                                                     fval = filled["value"]
                                                     for field in current_fields:
                                                         if field["name"] == fname:
                                                             field["value"] = fval
                                                             break
                                            break
                                    except:
                                        pass
                                        
                            if latest_pdf_path:
                                state["filled_pdf_path"] = latest_pdf_path
                                logger.info(f"Updated filled_pdf_path in streaming loop: {latest_pdf_path}")

                        if "messages" in output:
                             msgs = output["messages"]
                             state["messages"].extend(msgs)
                             output["messages"] = [m.model_dump() if hasattr(m, "model_dump") else m.dict() if hasattr(m, "dict") else m for m in msgs]

                    elif node_name == "update_state":
                        if "form_fields" in output:
                            state["form_fields"] = output["form_fields"]
                        if "filled_pdf_path" in output:
                            state["filled_pdf_path"] = output["filled_pdf_path"]
                    
                    elif node_name == "analyze_pdf":
                         if "form_fields" in output:
                            state["form_fields"] = output["form_fields"]

                # Format event as SSE
                # Ensure all data in event is JSON serializable
                # LangGraph output usually contains objects (Messages)
                import json
                
                # Helper to recursive serialize
                def make_serializable(obj):
                    if hasattr(obj, "model_dump"):
                        return obj.model_dump()
                    if hasattr(obj, "dict"):
                        return obj.dict()
                    if isinstance(obj, list):
                        return [make_serializable(x) for x in obj]
                    if isinstance(obj, dict):
                        return {k: make_serializable(v) for k, v in obj.items()}
                    return obj

                serializable_event = make_serializable(event)

                event_data = StreamEvent(
                    event_type="update",
                    data=serializable_event
                ).model_dump_json()
                
                yield f"data: {event_data}\n\n"
            
            # Save the final accumulated state to the database
            # This ensures the download endpoint finds the filled_pdf_path
            # We must serialize the state (convert objects to dicts) before saving
            serializable_state = make_serializable(state)
            await session_manager.update_session(request.session_id, serializable_state)
            
        except Exception as e:
            logger.error(f"Streaming error: {e}")
            error_event = StreamEvent(
                event_type="error",
                data={"error": str(e)}
            ).model_dump_json()
            yield f"data: {error_event}\n\n"
    
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream"
    )

@app.get("/sessions/{session_id}/download")
async def download_filled_pdf(session_id: str):
    """Download the filled PDF."""
    state = await session_manager.get_session(session_id)
    if not state:
        logger.error(f"Download failed: Session {session_id} not found")
        raise HTTPException(status_code=404, detail="Session not found")
    
    filled_pdf_path = state.get("filled_pdf_path")
    logger.info(f"Download request for session {session_id}. Path in state: {filled_pdf_path}")
    
    if not filled_pdf_path:
        logger.error(f"Download failed: filled_pdf_path missing in state. Keys present: {list(state.keys())}")
        raise HTTPException(status_code=404, detail="Filled PDF path not found in session state")
        
    path_obj = Path(filled_pdf_path)
    if not path_obj.exists():
        logger.error(f"Download failed: File not found at {filled_pdf_path}")
        raise HTTPException(status_code=404, detail="Filled PDF file not found on server")
    
    return FileResponse(
        filled_pdf_path,
        media_type="application/pdf",
        filename=f"filled_form_{session_id}.pdf"
    )


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "version": "2.0.0"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host=settings.backend_host,
        port=settings.backend_port,
        log_level="info"
    )
