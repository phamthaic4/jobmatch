"""Skill extraction endpoints."""

import json
from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from ..config import settings
from ..dependencies import get_extractor
from ..schemas import ExtractSkillsRequest, ExtractSkillsResponse, SkillSpan
from ..services.ner_model import ModelUnavailableError, SkillExtractor
from ..services.normalizer import normalize_skill
from ..services.pdf import (
    MAX_IMAGE_BYTES,
    MAX_PDF_BYTES,
    PdfError,
    extract_image_text,
    extract_pdf_text,
)

router = APIRouter(tags=["skills"])
MAX_UPLOAD_BODY_BYTES = max(MAX_PDF_BYTES, MAX_IMAGE_BYTES) + 64 * 1024
IMAGE_TYPES = {"image/jpeg", "image/png"}
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png")


@dataclass
class ExtractionInput:
    payload: ExtractSkillsRequest
    page_count: int | None = None
    warnings: list[str] | None = None


def _validate_payload(value: object) -> ExtractSkillsRequest:
    try:
        payload = ExtractSkillsRequest.model_validate(value)
    except ValidationError as exc:
        errors = [{**error, "loc": ("body", *error["loc"])} for error in exc.errors()]
        raise RequestValidationError(errors) from exc
    if not payload.text.strip():
        raise HTTPException(422, "text must not be empty")
    if len(payload.text) > settings.max_text_length:
        raise HTTPException(413, f"text too long (max {settings.max_text_length} characters)")
    return payload


async def _read_input(request: Request) -> ExtractionInput:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type not in {"application/json", "multipart/form-data"}:
        raise HTTPException(415, "D\u00f9ng application/json cho text ho\u1eb7c multipart/form-data cho PDF/JPG/PNG.")
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > MAX_UPLOAD_BODY_BYTES:
            raise HTTPException(413, "Nội dung upload quá lớn. PDF/JPG/PNG tối đa 5 MiB.")
        chunks.extend(chunk)
    body = bytes(chunks)
    if media_type == "application/json":
        try:
            value = json.loads(body)
        except (ValueError, UnicodeDecodeError) as exc:
            raise HTTPException(422, "JSON không hợp lệ.") from exc
        return ExtractionInput(_validate_payload(value))

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    bounded_request = Request(request.scope, receive)
    async with bounded_request.form(max_files=1, max_fields=1, max_part_size=1024) as form:
        if set(form) - {"file", "normalize"} or len(form.getlist("file")) != 1 or len(form.getlist("normalize")) > 1:
            raise HTTPException(422, "G\u1eedi \u0111\u00fang m\u1ed9t PDF/JPG/PNG trong tr\u01b0\u1eddng file; ch\u1ec9 h\u1ed7 tr\u1ee3 th\u00eam tr\u01b0\u1eddng normalize.")
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            raise HTTPException(422, "Tr\u01b0\u1eddng file ph\u1ea3i l\u00e0 PDF, JPG, JPEG ho\u1eb7c PNG.")
        filename = (upload.filename or "").lower()
        is_pdf = filename.endswith(".pdf")
        is_image = filename.endswith(IMAGE_EXTENSIONS)
        content_type = (upload.content_type or "").lower()
        valid_type = content_type in {"application/pdf", "application/octet-stream", "", *IMAGE_TYPES}
        if (not is_pdf and not is_image) or not valid_type:
            raise HTTPException(415, "Ch\u1ec9 h\u1ed7 tr\u1ee3 file PDF, JPG, JPEG ho\u1eb7c PNG.")
        if is_image and content_type in IMAGE_TYPES:
            png_mismatch = filename.endswith(".png") and content_type != "image/png"
            jpeg_mismatch = filename.endswith((".jpg", ".jpeg")) and content_type != "image/jpeg"
            if png_mismatch or jpeg_mismatch:
                raise HTTPException(415, "Ph\u1ea7n m\u1edf r\u1ed9ng v\u00e0 MIME type c\u1ee7a file kh\u00f4ng kh\u1edbp.")
        if (is_pdf and content_type in IMAGE_TYPES) or (is_image and content_type == "application/pdf"):
            raise HTTPException(415, "Ph\u1ea7n m\u1edf r\u1ed9ng v\u00e0 MIME type c\u1ee7a file kh\u00f4ng kh\u1edbp.")
        data = await upload.read(MAX_UPLOAD_BODY_BYTES)
        if is_image:
            actual_type = "image/png" if data.startswith(b"\x89PNG\r\n\x1a\n") else "image/jpeg" if data.startswith(b"\xff\xd8\xff") else None
            expected_type = "image/png" if filename.endswith(".png") else "image/jpeg"
            if actual_type is not None and actual_type != expected_type:
                raise HTTPException(415, "Nội dung ảnh không khớp phần mở rộng file.")
        # Reject invalid options before spending resources on decoding/OCR.
        normalize = _validate_payload({"text": "x", "normalize": form.get("normalize", "true")}).normalize
        try:
            reader = extract_pdf_text if is_pdf else extract_image_text
            pdf = await run_in_threadpool(reader, data, min(settings.max_text_length, 8000))
        except PdfError as exc:
            raise HTTPException(exc.status_code, str(exc)) from exc
        payload = _validate_payload({"text": pdf.text, "normalize": normalize})
    return ExtractionInput(payload, pdf.page_count, pdf.warnings)


@router.post(
    "/extract-skills",
    response_model=ExtractSkillsResponse,
    summary="Extract IT skills from text or PDF/JPG/PNG (5 MiB maximum)",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": ExtractSkillsRequest.model_json_schema()},
                "multipart/form-data": {
                    "schema": {
                        "type": "object", "required": ["file"],
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                            "normalize": {"type": "boolean", "default": True},
                        },
                    },
                },
            },
        },
    },
)
def extract_skills(
    source: ExtractionInput = Depends(_read_input),
    extractor: SkillExtractor = Depends(get_extractor),
) -> ExtractSkillsResponse:
    payload = source.payload
    try:
        spans, latency_ms = extractor.extract_with_latency(payload.text)
    except ModelUnavailableError as exc:
        raise HTTPException(503, str(exc)) from exc

    spans = [
        SkillSpan(
            skill=normalize_skill(span.skill) if payload.normalize else span.skill,
            start=span.start,
            end=span.end,
        )
        for span in spans
    ]
    skills = list(dict.fromkeys(span.skill for span in spans))
    return ExtractSkillsResponse(
        text=payload.text,
        page_count=source.page_count,
        warnings=source.warnings or [],
        skills=skills,
        spans=spans,
        count=len(skills),
        latency_ms=round(latency_ms, 2),
        model="vinai/phobert-base (fine-tuned)",
        backend=extractor.backend,
    )
