FROM python:3.12-slim AS dependencies

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=5
WORKDIR /app
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
RUN pip install --no-cache-dir --progress-bar off torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt ./
RUN pip install --no-cache-dir --progress-bar off -r requirements.txt

# Independent, dependency-free stage. A clean Git checkout needs no local models/.
FROM python:3.12-slim AS model
COPY app/model_artifacts.py /build/model_artifacts.py
RUN python /build/model_artifacts.py /model

FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    JOBMATCH_ENV=production \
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
COPY app ./app
COPY --from=model /model ./models/phobert-ner/
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD python -c "import json, os, urllib.request; p=os.getenv('PORT', '8000'); h=json.load(urllib.request.urlopen('http://127.0.0.1:'+p+'/ready', timeout=4)); assert h['status']=='ok' and h['model_loaded']"
CMD ["python", "-m", "app.serve"]
