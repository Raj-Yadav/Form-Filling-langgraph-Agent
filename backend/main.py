"""FastAPI backend for form filling application."""

import uuid
from typing import AsyncGenerator
from datetime import datetime
from pathlib import Path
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
graph = compile_graph()


@app.on_event("startup")
async def startup_event():
    """
    Initialize services on startup.

    Purpose:
        Initializes the session manager and other required services when the application starts.
    """
    await session_manager.initialize()
    logger.info("FastAPI backend started")


@app.post("/sessions", response_model=SessionResponse)
async def create_session(request: SessionCreate):
    """
    Create a new form filling session.
    
    Purpose:
        Initializes a new session state with default values.

    Args:
        request (SessionCreate): The session creation request containing optional session_id.

    Returns:
        SessionResponse: The created session details.
    """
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


@app.get("/sessions/{session_id}")
async def get_session(session_id: str):
    """
    Get current session state.

    Purpose:
        Retrieves the current state of a session by ID.

    Args:
        session_id (str): The ID of the session.

    Returns:
        dict: The current session state object.
    """
    state = await session_manager.get_session(session_id)
    if not state:
        raise HTTPException(status_code=404, detail="Session not found")
        
    return state


@app.post("/sessions/{session_id}/upload-pdf", response_model=PDFUploadResponse)
async def upload_pdf(session_id: str, file: UploadFile = File(...)):
    """
    Upload a PDF form for processing.

    Purpose:
        Uploads and analyzes a PDF form to extract fields.

    Args:
        session_id (str): The session ID.
        file (UploadFile): The PDF file to upload.

    Returns:
        PDFUploadResponse: Response containing upload status and extracted fields.
    """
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
    from .tools.pdf_analyzer import PDFFormAnalyzer
    analyzer = PDFFormAnalyzer()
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
    """
    Upload a context file (PDF, DOCX, PPTX, image).

    Purpose:
        Uploads a reference document to be used for context.

    Args:
        session_id (str): The session ID.
        file (UploadFile): The context file.

    Returns:
        dict: Success status and filename.
    """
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
    """
    Invoke the agent with a user message (non-streaming).

    Purpose:
        Sends a message to the agent and gets a synchronous response.

    Args:
        request (MessageRequest): The user message request.

    Returns:
        MessageResponse: The agent's response and updated state.
    """
    state = await session_manager.get_session(request.session_id)
    if not state:
        raise HTTPException(status_code=404, detail="Session not found")
    
    # Add user message
    state["messages"].append({
        "role": "user",
        "content": request.message
    })
    
    # Run graph
    result = await graph.ainvoke(state)
    
    # Update session with final state
    await session_manager.update_session(request.session_id, result)
    
    # Extract last message
    last_message = ""
    if result["messages"]:
        last_msg = result["messages"][-1]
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
    """
    Stream agent execution with real-time updates (SSE).

    Purpose:
        Streams the agent's execution steps and responses via Server-Sent Events.

    Args:
        request (MessageRequest): The user message request.

    Returns:
        StreamingResponse: SSE stream of graph events.
    """
    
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
            
            # Rehydrate messages and tool_results
            if state.get("messages"):
                state["messages"] = convert_to_messages(state["messages"])
                
            if state.get("tool_results"):
                rehydrated_results = []
                for res in state["tool_results"]:
                    if isinstance(res, dict):
                        tool_id = res.get("tool_call_id", res.get("id", "unknown")) 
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
                for node_name, output in event.items():
                    if node_name == "agent":
                        if "messages" in output:
                            msgs = output["messages"]
                            state["messages"].extend(msgs)
                            output["messages"] = [m.model_dump() if hasattr(m, "model_dump") else m.dict() if hasattr(m, "dict") else m for m in msgs]
                    
                    elif node_name == "tools":
                        if "tool_results" in output:
                            state["tool_results"] = output["tool_results"]
                            
                            # Fallback: Check for PDF filler success directly
                            import json
                            results = output["tool_results"]
                            latest_pdf_path = None
                            
                            for res in reversed(results):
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
                import json
                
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

@app.post("/sessions/{session_id}/generate-pdf")
async def generate_pdf(session_id: str, request: Request):
    """
    Generate the final PDF from verified field values.

    Purpose:
        Uses the PDF Form Filler tool to generate a PDF with the user-verified data.

    Args:
        session_id (str): The session ID.
        request (Request): HTTP request containing 'field_values'.

    Returns:
        dict: Success status and path to the generated PDF.
    """
    body = await request.json()
    field_values = body.get("field_values", {})
    
    state = await session_manager.get_session(session_id)
    if not state:
        raise HTTPException(status_code=404, detail="Session not found")
        
    pdf_path = state.get("pdf_path")
    if not pdf_path:
        raise HTTPException(status_code=400, detail="No PDF uploaded for this session")
        
    # Generate output path
    output_path = pdf_path.replace(".pdf", f"_verified_filled.pdf")
    
    from .tools.pdf_filler import PDFFormFiller
    filler = PDFFormFiller()
    
    try:
        result = await filler._arun(
            pdf_path=pdf_path,
            field_updates=field_values,
            output_path=output_path
        )
        
        if result.get("success"):
            # Update state with new path and values
            state["filled_pdf_path"] = output_path
            
            current_fields = state.get("form_fields", [])
            for fname, fval in field_values.items():
                for field in current_fields:
                    if field["name"] == fname:
                        field["value"] = fval
                        break
            state["form_fields"] = current_fields
            
            await session_manager.update_session(session_id, state)
            
            return {
                "success": True, 
                "message": "PDF generated successfully",
                "path": output_path
            }
        else:
             raise HTTPException(status_code=500, detail="Failed to fill PDF")
             
    except Exception as e:
        logger.error(f"Error generating PDF: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/sessions/{session_id}/download")
async def download_filled_pdf(session_id: str):
    """
    Download the filled PDF.

    Purpose:
        Serves the generated PDF file for download.

    Args:
        session_id (str): The session ID.

    Returns:
        FileResponse: The PDF file.
    """
    state = await session_manager.get_session(session_id)
    if not state:
        logger.error(f"Download failed: Session {session_id} not found")
        raise HTTPException(status_code=404, detail="Session not found")
    
    filled_pdf_path = state.get("filled_pdf_path")
    
    if not filled_pdf_path:
        logger.error(f"Download failed: filled_pdf_path missing in state.")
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
    """
    Health check endpoint.

    Purpose:
        Returns the health status of the API.
    
    Returns:
        dict: Status and version information.
    """
    return {"status": "healthy", "version": "2.0.0"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host=settings.backend_host,
        port=settings.backend_port,
        log_level="info"
    )
