"""Opt-in functional checks against real Tesseract, using synthetic CVs only.

JOBMATCH_TEST_OCR=1 python -m pytest -m ocr -q
Requires Tesseract and both vie/eng language data. This is not an OCR accuracy benchmark.
"""

import io
import os
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.services import pdf
from app.services.pdf import extract_image_text, extract_pdf_text

pytestmark = [
    pytest.mark.ocr,
    pytest.mark.skipif(os.getenv("JOBMATCH_TEST_OCR") != "1", reason="set JOBMATCH_TEST_OCR=1 to test real OCR"),
]


@pytest.fixture
def cv_image(monkeypatch):
    monkeypatch.setenv("JOBMATCH_ENABLE_OCR", "1")
    monkeypatch.setattr(pdf, "settings", replace(pdf.settings, enable_ocr=True))
    paths = [Path("C:/Windows/Fonts/arial.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")]
    font_path = next((path for path in paths if path.is_file()), None)
    if font_path is None:
        pytest.fail("Real OCR fixtures require Arial on Windows or fonts-dejavu-core on Linux.")
    font = ImageFont.truetype(str(font_path), 42)
    with Image.new("RGB", (1400, 500), "white") as image:
        draw = ImageDraw.Draw(image)
        draw.multiline_text((60, 60), "CV Backend Developer\nKỹ năng: Python, Docker và Kubernetes.\nDự án: API bằng Python.", font=font, fill="black", spacing=24)
        yield image


@pytest.mark.parametrize("format", ["PNG", "JPEG", "PDF"])
def test_real_ocr_recognizes_synthetic_cv(cv_image, format):
    data = io.BytesIO()
    if format == "PDF":
        import pymupdf

        cv_image.save(data, format="PNG")
        with pymupdf.open() as document:
            page = document.new_page(width=700, height=250)
            page.insert_image(page.rect, stream=data.getvalue())
            result = extract_pdf_text(document.tobytes(), 8000)
    else:
        cv_image.save(data, format=format)
        result = extract_image_text(data.getvalue(), 8000)
    assert {"Python", "Docker", "Kubernetes"} <= set(result.text.replace(",", "").replace(".", "").split())
    assert result.page_count == 1
    assert any("OCR" in warning for warning in result.warnings)


@pytest.mark.slow
def test_real_image_ocr_and_ner_api(cv_image):
    from fastapi.testclient import TestClient

    from app.main import app

    data = io.BytesIO()
    cv_image.save(data, format="PNG")
    response = TestClient(app).post("/extract-skills", files={"file": ("cv.png", data.getvalue(), "image/png")})
    assert response.status_code == 200, response.text
    body = response.json()
    assert {"python", "docker", "kubernetes"} <= set(body["skills"])
    for span in body["spans"]:
        assert body["text"][span["start"]:span["end"]].strip()
