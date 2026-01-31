"""Tests for backend tools."""

import pytest
import aiofiles
from backend.tools.pdf_analyzer import PDFFormAnalyzer
from backend.tools.pdf_filler import PDFFormFiller

@pytest.mark.asyncio
async def test_pdf_analyzer(sample_pdf_path):
    """Test extracting fields from a PDF."""
    analyzer = PDFFormAnalyzer()
    
    result = await analyzer._arun(sample_pdf_path)
    
    assert result["success"] is True
    assert result["field_count"] == 1
    assert result["fields"][0]["name"] == "full_name"
    assert result["fields"][0]["type"] == "Text"

@pytest.mark.asyncio
async def test_pdf_filler(sample_pdf_path, tmp_path):
    """Test filling a PDF form field."""
    filler = PDFFormFiller()
    output_path = tmp_path / "filled_test.pdf"
    
    field_updates = {"full_name": "Jane Doe"}
    
    result = await filler._arun(
        pdf_path=sample_pdf_path,
        field_updates=field_updates,
        output_path=str(output_path)
    )
    
    assert result["success"] is True
    assert result["filled_count"] == 1
    assert result["filled_fields"][0]["field"] == "full_name"
    assert result["filled_fields"][0]["value"] == "Jane Doe"
    
    # Verify the file was created
    assert output_path.exists()
