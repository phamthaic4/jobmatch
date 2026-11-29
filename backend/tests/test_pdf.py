import io
import re
import subprocess
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.dependencies import get_extractor
from app.main import app
from app.routers import skills as skills_router
from app.services import pdf as pdf_service
from app.services.ner_model import SkillSpan


def make_pdf(texts=("Python and Docker",), password=None):
    writer = PdfWriter()
    for text in texts:
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})
        })
        stream = DecodedStreamObject()
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream.set_data(f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    if password is not None:
        writer.encrypt(password)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class FakeExtractor:
    backend = "test"

    def extract_with_latency(self, text):
        return [SkillSpan(m.group(), m.start(), m.end()) for m in re.finditer(r"Python|Docker|K8S", text)], 1.0


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, get_extractor, lambda: FakeExtractor())
    return TestClient(app)


def upload(client, content, name="cv.pdf", media="application/pdf", data=None):
    return client.post("/extract-skills", files={"file": (name, content, media)}, data=data)


def test_png_upload_uses_image_ocr(client, monkeypatch):
    from PIL import Image

    image = io.BytesIO()
    Image.new("RGB", (40, 40), "white").save(image, format="PNG")
    monkeypatch.setattr(
        skills_router,
        "extract_image_text",
        lambda data, limit: pdf_service.PdfText("Python Docker", 1, ["ocr"]),
    )
    response = upload(client, image.getvalue(), "cv.png", "image/png")
    assert response.status_code == 200
    assert response.json()["text"] == "Python Docker"
    assert response.json()["page_count"] == 1


def test_pdf_upload_returns_source_and_all_spans(client):
    response = upload(client, make_pdf(("Python Python", "Docker")))
    assert response.status_code == 200
    body = response.json()
    assert body["page_count"] == 2
    assert body["skills"] == ["python", "docker"]
    assert body["count"] == 2
    assert len(body["spans"]) == 3
    assert body["warnings"] == []
    for span in body["spans"]:
        assert body["text"][span["start"]:span["end"]].lower() == span["skill"]


def test_pdf_normalize_false(client):
    response = upload(client, make_pdf(("K8S",)), data={"normalize": "false"})
    assert response.status_code == 200
    assert response.json()["skills"] == ["K8S"]


def test_pdf_empty_pages_warn_without_hiding_readable_text(client):
    response = upload(client, make_pdf(("Python", "", "Docker")))
    assert response.status_code == 200
    assert response.json()["text"] == "Python\n\nDocker"
    assert response.json()["page_count"] == 3
    assert "trang 2" in response.json()["warnings"][0]


def test_json_preserves_whitespace_and_unicode_offsets(client):
    text = "  \n\U0001f4bc Python và Docker  \n"
    response = client.post("/extract-skills", json={"text": text})
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == text
    assert body["page_count"] is None
    assert body["warnings"] == []
    assert body["spans"][0]["start"] == text.index("Python")


@pytest.mark.parametrize("content,status,message", [
    (b"", 422, "trống"),
    (b"not a PDF", 415, "PDF"),
    (b"%PDF-1.7\nbroken", 422, "hỏng"),
    (b"%PDF-" + b"x" * pdf_service.MAX_PDF_BYTES, 413, "5 MiB"),
], ids=["empty", "not-pdf", "broken", "too-large"])
def test_bad_pdf_is_rejected(client, content, status, message):
    response = upload(client, content)
    assert response.status_code == status
    assert message in response.json()["detail"]


@pytest.mark.parametrize("name,media", [("cv.txt", "application/pdf"), ("cv.pdf", "image/png")])
def test_unsupported_upload_type(client, name, media):
    assert upload(client, make_pdf(), name, media).status_code == 415


def test_octet_stream_pdf_is_accepted(client):
    assert upload(client, make_pdf(), "cv.PDF", "application/octet-stream").status_code == 200


def test_pdf_header_may_have_leading_whitespace(client):
    response = upload(client, b"\n\r\n" + make_pdf())
    assert response.status_code == 200


@pytest.mark.parametrize("password", ["secret", ""])
def test_encrypted_pdf_is_rejected_even_with_empty_password(client, password):
    response = upload(client, make_pdf(password=password))
    assert response.status_code == 422
    assert "mật khẩu" in response.json()["detail"]


@pytest.mark.parametrize("texts,status,message", [
    ((), 422, "không có trang"),
    (("", ""), 422, "OCR"),
    (("Python",) * 21, 413, "20 trang"),
    (("a" * 8001,), 413, "8000"),
], ids=["no-pages", "scanned", "too-many-pages", "too-much-text"])
def test_pdf_document_limits(client, texts, status, message):
    response = upload(client, make_pdf(texts))
    assert response.status_code == status
    assert message in response.json()["detail"]


def test_pdf_parser_timeout_is_actionable(client, monkeypatch):
    process = MagicMock()
    process.__enter__.return_value = process
    process.communicate.side_effect = [subprocess.TimeoutExpired("pdf", 15), (b"", None)]
    terminate = MagicMock()
    monkeypatch.setattr(pdf_service.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(pdf_service, "_terminate_worker", terminate)
    response = upload(client, make_pdf())
    assert response.status_code == 422
    assert "quá thời gian" in response.json()["detail"]
    terminate.assert_called_once_with(process)


def test_pdf_worker_resource_failure_is_actionable(client, monkeypatch):
    process = MagicMock()
    process.__enter__.return_value = process
    process.communicate.return_value = (b"", None)
    process.returncode = -9
    monkeypatch.setattr(pdf_service.subprocess, "Popen", lambda *args, **kwargs: process)
    response = upload(client, make_pdf())
    assert response.status_code == 422
    assert "tài nguyên" in response.json()["detail"]


def test_no_ambiguous_text_and_file_request(client):
    assert upload(client, make_pdf(), data={"text": "Python"}).status_code == 422


def test_missing_file_and_invalid_normalize(client):
    response = client.post("/extract-skills", files={"normalize": (None, "true")})
    assert response.status_code == 422
    assert upload(client, make_pdf(), data={"normalize": "not-bool"}).status_code == 422


def test_duplicate_files_and_fields_are_rejected(client):
    response = client.post("/extract-skills", files=[
        ("file", ("a.pdf", make_pdf(), "application/pdf")),
        ("file", ("b.pdf", make_pdf(), "application/pdf")),
    ])
    assert response.status_code == 400
    response = client.post("/extract-skills", files=[
        ("file", ("a.pdf", make_pdf(), "application/pdf")),
        ("normalize", (None, "true")),
        ("normalize", (None, "false")),
    ])
    assert response.status_code == 400


def test_chunked_body_limit_does_not_trust_content_length(client):
    response = client.post("/extract-skills", content=iter([b"x" * (1024 * 1024)] * 6),
                           headers={"Content-Type": "multipart/form-data; boundary=x"})
    assert response.status_code == 413


def test_invalid_json_and_unsupported_media(client):
    assert client.post("/extract-skills", content=b"{", headers={"Content-Type": "application/json"}).status_code == 422
    assert client.post("/extract-skills", content=b"Python", headers={"Content-Type": "text/plain"}).status_code == 415
    assert client.post("/extract-skills", json={"text": " \n "}).status_code == 422


def test_complex_page_stream_is_rejected(client):
    response = upload(client, make_pdf((" " * pdf_service.MAX_PAGE_STREAM_BYTES,)))
    assert response.status_code == 413
    assert "phức tạp" in response.json()["detail"]


def test_multipart_without_boundary_is_rejected(client):
    response = client.post("/extract-skills", content=b"invalid", headers={"Content-Type": "multipart/form-data"})
    assert response.status_code == 400


@pytest.mark.slow
def test_real_model_finds_skills_after_multiple_pdf_windows():
    text = "Experience and project description. " * 100 + "Experience with Python, Docker and Kubernetes."
    response = upload(TestClient(app), make_pdf((text,)))
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == text
    assert {"python", "docker", "kubernetes"} <= set(body["skills"])
    for skill in ("python", "docker", "kubernetes"):
        assert any(span["skill"] == skill and span["start"] >= text.index("Experience with")
                   and text[span["start"]:span["end"]].lower() == skill for span in body["spans"])


def test_openapi_exposes_both_request_formats(client):
    content = client.get("/openapi.json").json()["paths"]["/extract-skills"]["post"]["requestBody"]["content"]
    assert set(content) == {"application/json", "multipart/form-data"}
    assert content["multipart/form-data"]["schema"]["properties"]["file"]["format"] == "binary"
