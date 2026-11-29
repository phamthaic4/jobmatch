import io
import json
import logging
import math
import os
import shutil
import signal
import subprocess
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path

from ..config import settings

MAX_PDF_BYTES = 5 * 1024 * 1024
MAX_IMAGE_BYTES = MAX_PDF_BYTES
MAX_PDF_PAGES = 20
PDF_TIMEOUT_SECONDS = 15
MAX_PAGE_STREAM_BYTES = 2 * 1024 * 1024
PDF_HEADER_SCAN_BYTES = 1024
OCR_DPI = 200
MAX_OCR_PIXELS = 16_000_000
OCR_TIMEOUT_SECONDS = 8


class PdfError(ValueError):
    def __init__(self, message: str, status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class PdfText:
    text: str
    page_count: int
    warnings: list[str]


def extract_image_text(data: bytes, max_text_length: int) -> PdfText:
    """Validate, decode and OCR untrusted images outside the API process."""
    if not data:
        raise PdfError("Ảnh đang trống.")
    if len(data) > MAX_IMAGE_BYTES:
        raise PdfError("Ảnh vượt quá 5 MiB.", 413)
    return _run_worker(data, max_text_length, "image")


def _ocr_image(image) -> str:
    if not settings.enable_ocr:
        raise PdfError("OCR chưa bật. Hãy bật JOBMATCH_ENABLE_OCR=1 trên máy chủ hoặc dán text.")
    try:
        import pytesseract
    except ImportError as exc:
        raise PdfError("Máy chủ chưa cài pytesseract. Hãy cài dependency OCR hoặc dán text.") from exc

    command = settings.tesseract_cmd or shutil.which("tesseract")
    if not command and sys.platform == "win32":
        candidate = Path(os.getenv("PROGRAMFILES", "C:/Program Files")) / "Tesseract-OCR" / "tesseract.exe"
        if candidate.is_file():
            command = str(candidate)
    if not command:
        raise PdfError("Máy chủ chưa tìm thấy Tesseract OCR. Hãy cài hoặc đặt JOBMATCH_TESSERACT_CMD, hoặc dán text.")
    try:
        languages = subprocess.run(
            [command, "--list-langs"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=OCR_TIMEOUT_SECONDS, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PdfError("Không khởi chạy được Tesseract OCR. Hãy kiểm tra cấu hình hoặc dán text.") from exc
    available = set(languages.stdout.decode("utf-8", errors="replace").splitlines())
    missing = {"vie", "eng"} - {language.strip() for language in available}
    if languages.returncode or missing:
        raise PdfError("Máy chủ thiếu dữ liệu OCR tiếng Việt/Anh (vie và eng). Hãy cài đủ ngôn ngữ hoặc dán text.")
    pytesseract.pytesseract.tesseract_cmd = command
    try:
        return pytesseract.image_to_string(image, lang="vie+eng", timeout=OCR_TIMEOUT_SECONDS).replace("\x00", "").strip()
    except RuntimeError as exc:
        raise PdfError("OCR không thành công hoặc quá thời gian. Hãy dùng ảnh rõ hơn hoặc dán text.") from exc
    except OSError as exc:
        raise PdfError("Không thể chạy OCR. Hãy kiểm tra Tesseract hoặc dán text.") from exc


def _read_image(data: bytes, max_text_length: int) -> PdfText:
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in {"JPEG", "PNG"}:
                    raise PdfError("Chỉ hỗ trợ ảnh JPEG hoặc PNG, không chỉ đổi phần mở rộng file.", 415)
                if image.width * image.height > MAX_OCR_PIXELS:
                    raise PdfError("Ảnh vượt quá 16 triệu pixel. Hãy giảm độ phân giải.", 413)
                if getattr(image, "n_frames", 1) != 1:
                    raise PdfError("Chỉ hỗ trợ ảnh một khung hình. Hãy xuất PNG/JPEG tĩnh hoặc dán text.")
                image.verify()
            with Image.open(io.BytesIO(data)) as source, ImageOps.exif_transpose(source) as image:
                if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
                    with image.convert("RGBA") as rgba, Image.new("RGB", image.size, "white") as rgb:
                        rgb.paste(rgba, mask=rgba.getchannel("A"))
                        text = _ocr_image(rgb)
                else:
                    with image.convert("RGB") as rgb:
                        text = _ocr_image(rgb)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise PdfError("Ảnh vượt quá giới hạn pixel. Hãy giảm độ phân giải.", 413) from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        if isinstance(exc, PdfError):
            raise
        raise PdfError("File ảnh không hợp lệ hoặc bị hỏng.") from exc
    if not text:
        raise PdfError("Ảnh không có nội dung đọc được sau OCR. Hãy dùng ảnh rõ hơn hoặc dán text.")
    if len(text) > max_text_length:
        raise PdfError(f"Text ảnh vượt quá {max_text_length} ký tự.", 413)
    return PdfText(text, 1, ["Đã dùng OCR cho ảnh. Hãy kiểm tra và sửa text trước khi phân tích."])


def _ocr_page(page) -> str:
    """OCR one rendered page. Imports stay lazy so text PDFs do not need OCR startup cost."""
    from PIL import Image

    pixels = math.ceil(page.rect.width * OCR_DPI / 72) * math.ceil(page.rect.height * OCR_DPI / 72)
    if pixels > MAX_OCR_PIXELS:
        raise PdfError("Trang PDF vượt quá 16 triệu pixel khi OCR. Hãy xuất trang nhỏ hơn.", 413)
    matrix = page.get_pixmap(dpi=OCR_DPI, alpha=False)
    with Image.frombytes("RGB", [matrix.width, matrix.height], matrix.samples) as image:
        return _ocr_image(image)


def _read_pdf(data: bytes, max_text_length: int) -> PdfText:
    from pypdf import PdfReader

    header_offset = data[:PDF_HEADER_SCAN_BYTES].find(b"%PDF-")
    if header_offset > 0:
        data = data[header_offset:]

    reader = PdfReader(io.BytesIO(data), strict=True)
    if reader.is_encrypted:
        raise PdfError("PDF được mã hoá hoặc có mật khẩu. Hãy xuất bản PDF không khoá.")
    page_count = len(reader.pages)
    if not page_count:
        raise PdfError("PDF không có trang nào.")
    if page_count > MAX_PDF_PAGES:
        raise PdfError(f"PDF vượt quá {MAX_PDF_PAGES} trang.", 413)
    texts: list[str] = []
    empty_pages: list[str] = []
    ocr_pages: list[str] = []
    ocr_failures: list[str] = []
    length = 0
    rendered = None
    try:
        for number, page in enumerate(reader.pages, start=1):
            contents = page.get_contents()
            if contents is not None and len(contents.get_data()) > MAX_PAGE_STREAM_BYTES:
                raise PdfError("PDF có trang quá phức tạp. Hãy xuất PDF đơn giản hơn hoặc dán text.", 413)
            text = (page.extract_text() or "").replace("\x00", "").strip()
            if not text and settings.enable_ocr:
                try:
                    import pymupdf

                    if rendered is None:
                        rendered = pymupdf.open(stream=data, filetype="pdf")
                    text = _ocr_page(rendered[number - 1])
                except PdfError as exc:
                    if exc.status_code == 413:
                        raise
                    ocr_failures.append(f"trang {number}: {exc}")
                except Exception:
                    ocr_failures.append(f"trang {number}: thiếu công cụ OCR hoặc ảnh không đọc được")
                if text:
                    ocr_pages.append(str(number))
            if not text:
                empty_pages.append(str(number))
            else:
                length += len(text) + (2 if texts else 0)
                if length > max_text_length:
                    raise PdfError(f"Text PDF vượt quá {max_text_length} ký tự. Hãy chọn phần CV ngắn hơn.", 413)
                texts.append(text)
    finally:
        if rendered is not None:
            rendered.close()
    if not texts:
        detail = " ".join(ocr_failures[:1])
        raise PdfError(
            "PDF không có nội dung đọc được. Với PDF scan, hãy bật JOBMATCH_ENABLE_OCR=1 "
            f"và cài Tesseract OCR (vie và eng), hoặc dán text. {detail}".strip()
        )
    warnings = []
    if empty_pages:
        warnings.append(
            f"Không đọc được nội dung ở trang {', '.join(empty_pages)} (trang trống hoặc ảnh không nhận dạng được)."
        )
    if ocr_pages:
        warnings.append(
            f"Đã dùng OCR cho trang {', '.join(ocr_pages)}. Hãy kiểm tra và sửa lại text trước khi phân tích."
        )
    if ocr_failures:
        warnings.append(
            f"Chưa OCR được {'; '.join(ocr_failures)}."
        )
    return PdfText(text="\n\n".join(texts), page_count=page_count, warnings=warnings)


def extract_pdf_text(data: bytes, max_text_length: int) -> PdfText:
    if not data:
        raise PdfError("File PDF đang trống.")
    if len(data) > MAX_PDF_BYTES:
        raise PdfError("PDF vượt quá 5 MiB.", 413)
    header_offset = data[:PDF_HEADER_SCAN_BYTES].find(b"%PDF-")
    if header_offset < 0:
        raise PdfError("File không có định dạng PDF hợp lệ.", 415)
    data = data[header_offset:]
    return _run_worker(data, max_text_length, "pdf")


def _terminate_worker(process: subprocess.Popen) -> None:
    """Kill the parser and its Tesseract children, not just the Python parent."""
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()


def _run_worker(data: bytes, max_text_length: int, source: str) -> PdfText:
    label = "PDF" if source == "pdf" else "ảnh"
    # pytesseract imports NumPy; BLAS/OpenMP thread pools otherwise exhaust RLIMIT_AS.
    # Scope these limits to the parser child, never the NER inference process.
    environment = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OMP_THREAD_LIMIT": "1"}
    try:
        with subprocess.Popen(
            [sys.executable, "-m", "app.services.pdf", str(max_text_length), source],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            start_new_session=os.name != "nt",
            env=environment,
        ) as process:
            try:
                output, _ = process.communicate(input=data, timeout=PDF_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired as exc:
                _terminate_worker(process)
                process.communicate()
                raise PdfError(f"Đọc {label} quá thời gian cho phép. Hãy dùng tệp đơn giản hơn hoặc dán text.") from exc
            if process.returncode != 0:
                raise PdfError(f"Không thể xử lý {label} trong giới hạn tài nguyên. Hãy dùng tệp đơn giản hơn hoặc dán text.")
    except OSError as exc:
        raise PdfError(f"Không khởi chạy được trình đọc {label}. Hãy thử lại hoặc dán text.") from exc
    try:
        body = json.loads(output)
    except (ValueError, UnicodeDecodeError) as exc:
        raise PdfError(f"Trình đọc {label} trả dữ liệu không hợp lệ. Hãy thử lại hoặc dán text.") from exc
    if not isinstance(body, dict):
        raise PdfError(f"Trình đọc {label} trả dữ liệu không hợp lệ.")
    if "error" in body:
        raise PdfError(body["error"], body["status"])
    try:
        return PdfText(**body)
    except TypeError as exc:
        raise PdfError(f"Trình đọc {label} trả dữ liệu không hợp lệ.") from exc


def _worker() -> None:
    # Both image decoding and PDF parsing stay outside the API; children inherit the cap.
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    logging.disable(logging.CRITICAL)
    try:
        data = sys.stdin.buffer.read(MAX_PDF_BYTES + 1)
        reader = _read_image if len(sys.argv) > 2 and sys.argv[2] == "image" else _read_pdf
        result = reader(data, int(sys.argv[1]))
        body = {"text": result.text, "page_count": result.page_count, "warnings": result.warnings}
    except PdfError as exc:
        body = {"error": str(exc), "status": exc.status_code}
    except Exception:
        body = {"error": "Tệp bị hỏng hoặc không đọc được. Hãy xuất lại tệp hoặc dán text.", "status": 422}
    sys.stdout.buffer.write(json.dumps(body, ensure_ascii=True).encode("utf-8"))


if __name__ == "__main__":
    _worker()
