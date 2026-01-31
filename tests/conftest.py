"""Pytest configuration and fixtures."""

import pytest
import os
import fitz  # PyMuPDF
from pathlib import Path
import asyncio
from typing import AsyncGenerator

# Ensure backend root is in python path
import sys
sys.path.append(str(Path(__file__).parent.parent))

@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for each test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()

@pytest.fixture
def sample_pdf_path(tmp_path):
    """Create a temporary PDF file with form fields for testing."""
    pdf_path = tmp_path / "test_form.pdf"
    
    # Create a new PDF using PyMuPDF
    doc = fitz.open()
    page = doc.new_page()
    
    # Add a text form widget
    widget = fitz.Widget()
    widget.field_type = fitz.PDF_WIDGET_TYPE_TEXT
    widget.rect = fitz.Rect(50, 50, 200, 70)
    widget.text_color = [0, 0, 0]
    widget.field_name = "full_name"
    page.add_widget(widget)
    
    doc.save(pdf_path)
    doc.close()
    
    return str(pdf_path)

@pytest.fixture
def sample_context_file(tmp_path):
    """Create a temporary text file for context."""
    file_path = tmp_path / "context.txt"
    file_path.write_text("My name is John Doe.")
    return str(file_path)
