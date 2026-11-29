"""Deterministic OCR, image-validation and worker regressions; no Tesseract needed."""

import io
import subprocess
import sys
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PIL import Image
from test_pdf import client as client  # noqa: F401
from test_pdf import make_pdf, upload

from app.config import Settings
from app.services import pdf


def image_bytes(format="PNG", mode="RGB", color="white", exif=None):
    buffer = io.BytesIO()
    with Image.new(mode, (40, 20), color) as image:
        image.save(buffer, format=format, **({"exif": exif} if exif else {}))
    return buffer.getvalue()


@pytest.fixture
def ocr_runtime(monkeypatch):
    module = SimpleNamespace(
        pytesseract=SimpleNamespace(tesseract_cmd=""),
        image_to_string=MagicMock(return_value="  Python và Docker\x00 \n"),
    )
    monkeypatch.setitem(sys.modules, "pytesseract", module)
    monkeypatch.setattr(pdf, "settings", replace(pdf.settings, enable_ocr=True, tesseract_cmd="fake-tesseract"))
    monkeypatch.setattr(pdf.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess([], 0, b"vie\neng\n"))
    return module


def test_ocr_is_opt_in(monkeypatch):
    monkeypatch.delenv("JOBMATCH_ENABLE_OCR", raising=False)
    assert not Settings.from_env().enable_ocr
    monkeypatch.setenv("JOBMATCH_ENABLE_OCR", "1")
    assert Settings.from_env().enable_ocr


def test_disabled_ocr_is_actionable(monkeypatch):
    monkeypatch.setattr(pdf, "settings", replace(pdf.settings, enable_ocr=False))
    with pytest.raises(pdf.PdfError, match="JOBMATCH_ENABLE_OCR=1"):
        pdf._ocr_image(None)


def test_missing_python_ocr_package_does_not_raise_unbound_local(ocr_runtime, monkeypatch):
    monkeypatch.setitem(sys.modules, "pytesseract", None)
    with pytest.raises(pdf.PdfError, match="pytesseract"):
        pdf._ocr_image(None)


def test_ocr_passes_language_and_timeout(ocr_runtime):
    image = object()
    assert pdf._ocr_image(image) == "Python và Docker"
    ocr_runtime.image_to_string.assert_called_once_with(image, lang="vie+eng", timeout=pdf.OCR_TIMEOUT_SECONDS)
    assert ocr_runtime.pytesseract.tesseract_cmd == "fake-tesseract"


@pytest.mark.parametrize("failure", [FileNotFoundError(), subprocess.TimeoutExpired("ocr", 8)])
def test_missing_or_unresponsive_engine_is_actionable(ocr_runtime, monkeypatch, failure):
    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(pdf.subprocess, "run", fail)
    with pytest.raises(pdf.PdfError, match="Tesseract"):
        pdf._ocr_image(None)


def test_missing_vietnamese_language_is_not_silent_english_fallback(ocr_runtime, monkeypatch):
    monkeypatch.setattr(pdf.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess([], 0, b"eng\nosd\n"))
    with pytest.raises(pdf.PdfError, match="vie và eng"):
        pdf._ocr_image(None)
    ocr_runtime.image_to_string.assert_not_called()


@pytest.mark.parametrize("failure", [RuntimeError("timeout"), OSError("binary missing")])
def test_ocr_engine_errors_are_actionable(ocr_runtime, failure):
    ocr_runtime.image_to_string.side_effect = failure
    with pytest.raises(pdf.PdfError, match="OCR"):
        pdf._ocr_image(None)


@pytest.mark.parametrize("format", ["PNG", "JPEG"])
def test_image_decoding_and_ocr_preserve_unicode(monkeypatch, format):
    monkeypatch.setattr(pdf, "_ocr_image", lambda image: "Kỹ năng: Python và Docker")
    result = pdf._read_image(image_bytes(format), 8000)
    assert result.text == "Kỹ năng: Python và Docker"
    assert result.page_count == 1
    assert "OCR" in result.warnings[0]


def test_transparent_png_is_composited_on_white(monkeypatch):
    seen = []

    def recognize(image):
        seen.append((image.mode, image.getpixel((0, 0))))
        return "Python"

    monkeypatch.setattr(pdf, "_ocr_image", recognize)
    pdf._read_image(image_bytes(mode="RGBA", color=(0, 0, 0, 0)), 8000)
    assert seen == [("RGB", (255, 255, 255))]


def test_exif_rotation_is_applied_before_ocr(monkeypatch):
    exif = Image.Exif()
    exif[274] = 6
    sizes = []
    monkeypatch.setattr(pdf, "_ocr_image", lambda image: sizes.append(image.size) or "Python")
    pdf._read_image(image_bytes("JPEG", exif=exif), 8000)
    assert sizes == [(20, 40)]


def test_animated_png_is_not_silently_truncated_to_first_frame():
    buffer = io.BytesIO()
    with Image.new("RGB", (40, 20), "white") as first, Image.new("RGB", (40, 20), "black") as second:
        first.save(buffer, format="PNG", save_all=True, append_images=[second], duration=100)
    with pytest.raises(pdf.PdfError, match="một khung hình"):
        pdf._read_image(buffer.getvalue(), 8000)


@pytest.mark.parametrize("data,status,message", [
    (b"not an image", 422, "hỏng"),
    (image_bytes("BMP"), 415, "JPEG hoặc PNG"),
    (image_bytes()[:30], 422, "hỏng"),
])
def test_invalid_images_are_rejected_before_ocr(monkeypatch, data, status, message):
    recognize = MagicMock()
    monkeypatch.setattr(pdf, "_ocr_image", recognize)
    with pytest.raises(pdf.PdfError, match=message) as failure:
        pdf._read_image(data, 8000)
    assert failure.value.status_code == status
    recognize.assert_not_called()


def test_image_pixel_limit_is_checked_before_decoding(monkeypatch):
    monkeypatch.setattr(pdf, "MAX_OCR_PIXELS", 100)
    recognize = MagicMock()
    monkeypatch.setattr(pdf, "_ocr_image", recognize)
    with pytest.raises(pdf.PdfError) as failure:
        pdf._read_image(image_bytes(), 8000)
    assert failure.value.status_code == 413
    recognize.assert_not_called()


def test_pillow_decompression_bomb_warning_is_an_error(monkeypatch):
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 500)
    with pytest.raises(pdf.PdfError) as failure:
        pdf._read_image(image_bytes(), 8000)
    assert failure.value.status_code == 413


@pytest.mark.parametrize("text,limit,message", [("", 8000, "không có nội dung"), ("a" * 9, 8, "vượt quá 8")])
def test_image_text_limits(monkeypatch, text, limit, message):
    monkeypatch.setattr(pdf, "_ocr_image", lambda image: text)
    with pytest.raises(pdf.PdfError, match=message):
        pdf._read_image(image_bytes(), limit)


@pytest.mark.parametrize("data,status", [(b"", 422), (b"x" * (pdf.MAX_IMAGE_BYTES + 1), 413)], ids=["empty", "too-large"])
def test_image_upload_size_limits(data, status):
    with pytest.raises(pdf.PdfError) as failure:
        pdf.extract_image_text(data, 8000)
    assert failure.value.status_code == status


def test_pdf_render_pixel_limit_is_checked_before_allocation():
    page = SimpleNamespace(rect=SimpleNamespace(width=100_000, height=100_000), get_pixmap=MagicMock())
    with pytest.raises(pdf.PdfError) as failure:
        pdf._ocr_page(page)
    assert failure.value.status_code == 413
    page.get_pixmap.assert_not_called()


@pytest.mark.parametrize("failure", [None, pdf.PdfError("thiếu vie và eng"), pdf.PdfError("quá nhiều pixel", 413)])
def test_pdf_ocr_only_reads_empty_pages_and_always_closes_renderer(monkeypatch, failure):
    import pymupdf

    monkeypatch.setattr(pdf, "settings", replace(pdf.settings, enable_ocr=True))
    document = MagicMock()
    monkeypatch.setattr(pymupdf, "open", lambda *args, **kwargs: document)
    recognize = MagicMock(return_value="Kubernetes", side_effect=failure)
    monkeypatch.setattr(pdf, "_ocr_page", recognize)
    if failure and failure.status_code == 413:
        with pytest.raises(pdf.PdfError) as error:
            pdf._read_pdf(make_pdf(("Python", "")), 8000)
        assert error.value.status_code == 413
    else:
        result = pdf._read_pdf(make_pdf(("Python", "")), 8000)
        if failure:
            assert result.text == "Python"
            assert any("thiếu vie và eng" in warning for warning in result.warnings)
        else:
            assert result.text == "Python\n\nKubernetes"
            assert any("OCR cho trang 2" in warning for warning in result.warnings)
    recognize.assert_called_once()
    document.close.assert_called_once()


def test_disabled_pdf_ocr_keeps_readable_pages(monkeypatch):
    monkeypatch.setattr(pdf, "settings", replace(pdf.settings, enable_ocr=False))
    recognize = MagicMock()
    monkeypatch.setattr(pdf, "_ocr_page", recognize)
    result = pdf._read_pdf(make_pdf(("Python", "")), 8000)
    assert result.text == "Python"
    assert "trang 2" in result.warnings[0]
    recognize.assert_not_called()


@pytest.mark.parametrize("name,media,data", [
    ("cv.jpg", "image/png", image_bytes()),
    ("cv.png", "image/jpeg", image_bytes("JPEG")),
    ("cv.png", "image/png", image_bytes("JPEG")),
    ("cv.jpg", "image/jpeg", image_bytes()),
])
def test_image_extension_mime_and_magic_must_agree(client, name, media, data):
    assert upload(client, data, name, media).status_code == 415


@pytest.mark.parametrize("name,media,data", [
    ("cv.JPG", "application/octet-stream", image_bytes("JPEG")),
    ("cv.jpeg", "image/jpeg", image_bytes("JPEG")),
    ("cv.png", "image/png", image_bytes()),
])
def test_image_uploads_share_source_and_span_contract(client, monkeypatch, name, media, data):
    from app.routers import skills

    monkeypatch.setattr(skills, "extract_image_text", lambda data, limit: pdf.PdfText("Python Docker", 1, ["OCR result"]))
    body = upload(client, data, name, media).json()
    assert body["skills"] == ["python", "docker"]
    assert body["page_count"] == 1
    assert body["warnings"] == ["OCR result"]
    for span in body["spans"]:
        assert body["text"][span["start"]:span["end"]].lower() == span["skill"]


def test_invalid_normalize_is_rejected_before_ocr(client, monkeypatch):
    from app.routers import skills

    recognize = MagicMock()
    monkeypatch.setattr(skills, "extract_image_text", recognize)
    assert upload(client, image_bytes(), "cv.png", "image/png", data={"normalize": "bad"}).status_code == 422
    recognize.assert_not_called()


def test_image_upload_returns_actionable_disabled_ocr_error(client, monkeypatch):
    monkeypatch.setenv("JOBMATCH_ENABLE_OCR", "0")
    response = upload(client, image_bytes(), "cv.png", "image/png")
    assert response.status_code == 422
    assert "JOBMATCH_ENABLE_OCR=1" in response.json()["detail"]


@pytest.mark.parametrize("source", ["pdf", "image"])
def test_worker_timeout_terminates_children(monkeypatch, source):
    process = MagicMock()
    process.__enter__.return_value = process
    process.communicate.side_effect = [subprocess.TimeoutExpired("worker", 15), (b"", None)]
    terminate = MagicMock()
    spawn = MagicMock(return_value=process)
    monkeypatch.setattr(pdf.subprocess, "Popen", spawn)
    monkeypatch.setattr(pdf, "_terminate_worker", terminate)
    with pytest.raises(pdf.PdfError, match="quá thời gian"):
        pdf._run_worker(b"data", 8000, source)
    terminate.assert_called_once_with(process)
    assert spawn.call_args.args[0][-1] == source
    assert process.communicate.call_args_list[0].kwargs["timeout"] == pdf.PDF_TIMEOUT_SECONDS
    assert spawn.call_args.kwargs["env"]["OPENBLAS_NUM_THREADS"] == "1"
    assert spawn.call_args.kwargs["env"]["OMP_THREAD_LIMIT"] == "1"


@pytest.mark.parametrize("system", ["nt", "posix"])
def test_worker_termination_targets_process_tree(monkeypatch, system):
    operating_system = SimpleNamespace(name=system, killpg=MagicMock())
    monkeypatch.setattr(pdf, "os", operating_system)
    monkeypatch.setattr(pdf, "signal", SimpleNamespace(SIGKILL=9))
    process = MagicMock(pid=12345)
    process.poll.return_value = None
    run = MagicMock()
    monkeypatch.setattr(pdf.subprocess, "run", run)
    pdf._terminate_worker(process)
    if system == "nt":
        assert run.call_args.args[0] == ["taskkill", "/PID", "12345", "/T", "/F"]
    else:
        operating_system.killpg.assert_called_once_with(12345, pdf.signal.SIGKILL)
    process.kill.assert_called_once()


@pytest.mark.parametrize("output", [b"not json", b"[]", b"{}"])
def test_invalid_worker_output_is_actionable(monkeypatch, output):
    process = MagicMock()
    process.__enter__.return_value = process
    process.communicate.return_value = (output, None)
    process.returncode = 0
    monkeypatch.setattr(pdf.subprocess, "Popen", lambda *args, **kwargs: process)
    with pytest.raises(pdf.PdfError, match="không hợp lệ"):
        pdf._run_worker(b"data", 8000, "image")
