"""Smoke a running API with synthetic data only. Gemini/OCR calls require explicit flags."""

import argparse
import io
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

TEXT = "Tuyển Backend Developer. Yêu cầu Python, Docker và Kubernetes."


def request(base: str, path: str, method: str = "GET", body: bytes | None = None,
            headers: dict[str, str] | None = None) -> tuple[int, dict, dict]:
    query = urllib.request.Request(base + path, data=body, headers=headers or {}, method=method)
    try:
        response = urllib.request.urlopen(query, timeout=200)
    except urllib.error.HTTPError as exc:
        response = exc
    with response:
        content = response.read()
        try:
            parsed = json.loads(content)
        except ValueError:
            parsed = {}
        if not isinstance(parsed, dict):
            raise RuntimeError(f"{path} returned an unexpected JSON shape")
        return response.status, dict(response.headers.items()), parsed


def json_post(base: str, path: str, payload: dict, origin: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if origin:
        headers["Origin"] = origin
    status, response_headers, body = request(base, path, "POST", json.dumps(payload).encode(), headers)
    if status != 200:
        raise RuntimeError(f"{path} returned HTTP {status}")
    if origin and response_headers.get("access-control-allow-origin", response_headers.get("Access-Control-Allow-Origin")) != origin:
        raise RuntimeError(f"{path} did not allow the configured web origin")
    return body


def synthetic_document(format: str) -> bytes:
    # Optional dependency already supplied by backend/requirements.txt; no private CVs.
    from PIL import Image, ImageDraw, ImageFont

    with Image.new("RGB", (1400, 500), "white") as image:
        draw = ImageDraw.Draw(image)
        draw.multiline_text((60, 60), "CV Backend Developer\nSkills: Python, Docker, Kubernetes.\nProject: API with Python.",
                            font=ImageFont.load_default(size=42), fill="black", spacing=24)
        data = io.BytesIO()
        image.save(data, format=format)
        return data.getvalue()


def run(base: str, origin: str | None = None, ocr: bool = False, interview: bool = False) -> dict:
    started = time.monotonic()
    status, _, health = request(base, "/ready")
    if status != 200 or health.get("model_loaded") is not True:
        raise RuntimeError("/ready did not report a loaded model with HTTP 200")
    if origin:
        preflight = {"Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "Content-Type"}
        status, headers, _ = request(base, "/extract-skills", "OPTIONS", headers=preflight)
        allowed = {key.lower(): value for key, value in headers.items()}
        if status != 200 or allowed.get("access-control-allow-origin") != origin:
            raise RuntimeError("CORS preflight did not allow the exact web origin")
        preflight["Origin"] = "https://not-your-jobmatch-origin.invalid"
        status, headers, _ = request(base, "/extract-skills", "OPTIONS", headers=preflight)
        if status != 400 or any(key.lower() == "access-control-allow-origin" for key in headers):
            raise RuntimeError("CORS preflight did not reject an unrelated origin")
    # Exactly two concurrent requests: the same contract as the Analyzer.
    with ThreadPoolExecutor(max_workers=2) as executor:
        calls = [executor.submit(json_post, base, "/extract-skills", {"text": TEXT}, origin) for _ in range(2)]
        cv, jd = [call.result() for call in calls]
    for extraction in (cv, jd):
        if not {"python", "docker"} <= set(extraction.get("skills", [])):
            raise RuntimeError("Synthetic text extraction did not find the expected test skills")
    match = json_post(base, "/match", {"cv_skills": cv["skills"], "jd_skills": jd["skills"]}, origin)
    if match.get("missing") != [] or match.get("score") != 1:
        raise RuntimeError("Identical extracted skill lists did not fully match")
    documents = 0
    if ocr:
        if not health.get("ocr_enabled"):
            raise RuntimeError("--ocr requires JOBMATCH_ENABLE_OCR=1 on the API")
        for format, extension, mime in (("PNG", "png", "image/png"), ("JPEG", "jpg", "image/jpeg"), ("PDF", "pdf", "application/pdf")):
            boundary = "jobmatch-synthetic-smoke-boundary"
            body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="synthetic.{extension}"\r\nContent-Type: {mime}\r\n\r\n'.encode()
                    + synthetic_document(format) + f"\r\n--{boundary}--\r\n".encode())
            status, _, extraction = request(base, "/extract-skills", "POST", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})
            if status != 200 or not {"python", "docker"} <= set(extraction.get("skills", [])):
                raise RuntimeError(f"Synthetic {format} OCR smoke failed (HTTP {status})")
            documents += 1
    if interview:
        result = json_post(base, "/interview-prep", {"cv_skills": ["python"], "jd_skills": ["python", "docker"], "num_questions": 1}, origin)
        if len(result.get("questions", [])) != 1:
            raise RuntimeError("Interview smoke did not return exactly one question")
    return {"ready": True, "parallel_text_extractions": 2, "match_score": match["score"],
            "synthetic_ocr_documents": documents, "gemini_called": interview,
            "elapsed_seconds": round(time.monotonic() - started, 2)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", required=True)
    parser.add_argument("--web-origin")
    parser.add_argument("--ocr", action="store_true", help="Test synthetic PNG/JPEG/scanned PDF; requires Pillow locally")
    parser.add_argument("--interview", action="store_true", help="Explicitly call the deployed Gemini integration (may incur cost)")
    args = parser.parse_args()
    base = args.api_url.rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        parser.error("--api-url must be an http(s) URL without credentials/query/fragment")
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        parser.error("Public API smoke tests require HTTPS")
    try:
        print(json.dumps(run(base, args.web_origin, args.ocr, args.interview), indent=2))
    except (RuntimeError, OSError, ValueError) as exc:
        parser.exit(1, f"Smoke failed: {exc}\n")


if __name__ == "__main__":
    main()
