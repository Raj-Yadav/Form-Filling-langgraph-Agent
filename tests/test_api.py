"""Tests for FastAPI backend."""

import pytest
from fastapi.testclient import TestClient
from backend.main import app
from unittest.mock import MagicMock, patch

client = TestClient(app)

def test_health_check():
    """Test health check endpoint."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "version": "2.0.0"}

def test_create_session():
    """Test creating a new session."""
    # Mock database interaction
    with patch("backend.services.session_manager.SessionManager.create_session") as mock_create:
        response = client.post("/sessions", json={})
        assert response.status_code == 200
        assert "session_id" in response.json()

def test_upload_pdf_invalid_file():
    """Test uploading an invalid file type."""
    # We need a dummy session first or mock get_session
    session_id = "test-session"
    
    with patch("backend.services.session_manager.SessionManager.get_session", return_value={"session_id": session_id}):
        response = client.post(
            f"/sessions/{session_id}/upload-pdf",
            files={"file": ("test.txt", b"content", "text/plain")}
        )
        assert response.status_code == 400
        assert "Only PDF files allowed" in response.json()["detail"]
