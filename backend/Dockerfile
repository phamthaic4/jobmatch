FROM python:3.12-slim AS dependencies

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=5
WORKDIR /app
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
RUN --mount=type=cache,id=jobmatch-pip-linux,target=/root/.cache/pip,sharing=locked \
    pip install --progress-bar off torch --index-url https://download.pytorch.org/whl/cpu
COPY backend/requirements.txt ./
RUN --mount=type=cache,id=jobmatch-pip-linux,target=/root/.cache/pip,sharing=locked \
    pip install --progress-bar off -r requirements.txt

FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    JOBMATCH_MODEL_BACKEND=onnx \
    JOBMATCH_MODEL_DIR=/app/models/phobert-ner \
    JOBMATCH_ALLOW_DOWNLOAD=0 \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 tesseract-ocr tesseract-ocr-vie tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser
WORKDIR /app
COPY --from=dependencies /opt/venv /opt/venv
COPY backend/app ./app
COPY models/phobert-ner/model.onnx models/phobert-ner/config.json models/phobert-ner/tokenizer_config.json models/phobert-ner/vocab.txt models/phobert-ner/bpe.codes models/phobert-ner/added_tokens.json ./models/phobert-ner/
RUN python -c "from pathlib import Path; from app.services.ner_model import RELEASE_FILES, TOKENIZER_MEMBERS, _sha256; p=Path('models/phobert-ner'); assert _sha256(p/'model.onnx') == RELEASE_FILES['model.onnx'], 'Invalid ONNX checksum'; assert all((p/n).is_file() for n in TOKENIZER_MEMBERS)"
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD python -c "import json, urllib.request; h=json.load(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)); assert h['status']=='ok' and h['model_loaded']"
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
