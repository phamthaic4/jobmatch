# Free Public Deployment Guide — OCI Always Free A1 + Caddy HTTPS

This runbook deploys the full JobMatch stack (`api` + `web` + `caddy` reverse proxy with automatic Let's Encrypt HTTPS) on a single **$0/month** Oracle Cloud Infrastructure (OCI) **Always Free Ampere A1 (ARM64)** VM.

> **Status:** Packaging and config contract are ready in-repo; no cloud account, VM, secret or public URL has been provisioned yet. Never paste secrets or private CVs into Git, build arguments or logs.

## Why OCI Always Free A1 (and why other free tiers were ruled out)

- **API RAM requirement:** The ONNX PhoBERT checkpoint is ~513 MB on disk; local capped runs measured ~847 MiB–1.24 GiB (`docker stats`) and up to ~1.54 GiB cgroup peak under 1 CPU with synthetic OCR.
- **Render Free (512 MB):** Too small for the model and OCR worker.
- **Hugging Face Spaces Docker:** Requires a paid subscription to create.
- **Vercel Container Runtime / Registry:** Container Registry charges $0.10/GB for image storage, Hobby caps containers at 2 GB / 1 vCPU with 4.5 MB request-body ceiling, so it was removed.
- **OCI Always Free A1:** Documented Always Free allowance is up to **2 OCPUs and 12 GB RAM** (1,500 OCPU-hours / 9,000 GB-hours/month) in the tenancy's home region — plenty of headroom for `api` (4 GiB limit) + `web` (512 MiB) + `caddy` (256 MiB) at **$0**, with no external container registry needed (build directly on the VM).

> **OCI Free Tier caveats:** Sign-up typically requires phone + card verification (Oracle states the card is not charged unless you upgrade — **do not upgrade** or select paid/non-Always-Free shapes). A1 capacity varies by region, and OCI may reclaim idle A1 instances that fall below its 7-day utilization thresholds.

## Architecture on the VM

```text
Internet (HTTPS :443 / HTTP :80)
        │
        ▼
  Caddy (auto Let's Encrypt TLS, 6 MB body cap, security headers)
        ├── /health, /ready, /extract-skills, /match,
        │   /interview-prep, /openapi.json, /docs*, /redoc ──► api:8000 (non-root)
        └── everything else ──────────────────────────────────► web:3000 (non-root)
```

Because `web` is built with `NEXT_PUBLIC_API_URL=/` and full 5 MiB upload limit (`NEXT_PUBLIC_MAX_DOCUMENT_BYTES=5242880`), browser calls stay **same-origin** behind Caddy:
- No public backend port (`8000`/`3000` are never published to the host).
- `JOBMATCH_CORS_ORIGINS` stays empty in production.
- Automatic free HTTPS using `<VM-IP-with-dashes>.sslip.io` (zero DNS setup) or your own domain.

## 1. Provision an Always Free OCI VM

1. Sign up / sign in to [Oracle Cloud Free Tier](https://www.oracle.com/cloud/free/) (stay on Free Tier, **do not upgrade**).
2. Create a Compute Instance in your home region:
   - **Image:** Ubuntu 24.04 Minimal or Ubuntu 22.04 (aarch64 / ARM64)
   - **Shape:** `VM.Standard.A1.Flex` — **Always Free-eligible**, e.g. **2 OCPUs, 12 GB RAM** (or 2 OCPUs / 8 GB RAM)
   - **Boot volume:** 50–100 GB (Always Free includes up to 200 GB total)
   - **Networking:** Assign a public IPv4 address; download your SSH private key.
3. Open inbound TCP ports **80** and **443** (plus UDP **443** optional for HTTP/3) in the VCN's **Default Security List** (`0.0.0.0/0`).

## 2. Prepare the VM (Ubuntu)

SSH into the VM (`ssh -i <key> ubuntu@<PUBLIC_IP>`):

```bash
# Install Docker Engine + Compose plugin
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
newgrp docker

# Open ports 80 and 443 in the VM firewall (OCI Ubuntu images use iptables/ufw)
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p udp --dport 443 -j ACCEPT
sudo netfilter-persistent save || true
```

## 3. Configure and start the production stack

Clone the repo and create `.env` (never commit `.env`):

```bash
git clone https://github.com/phamthaic4/jobmatch.git
cd jobmatch
cp .env.example .env
```

Edit `.env` with your production values (replace `1-2-3-4` with your VM's public IPv4 using dashes, or use your own domain pointed to the VM):

```dotenv
JOBMATCH_ENV=production
JOBMATCH_DOMAIN=1-2-3-4.sslip.io
JOBMATCH_CORS_ORIGINS=
JOBMATCH_ENABLE_OCR=1
GOOGLE_API_KEY=your-gemini-api-key-here
```

Build natively on ARM64 and start the stack:

```bash
docker compose --env-file .env -f infra/docker-compose.prod.yml up --build -d --wait
docker compose --env-file .env -f infra/docker-compose.prod.yml ps
```

Notes on the build:
- The `backend/Dockerfile` `model` stage downloads pinned v1.0.0 `model.onnx` and `tokenizer.zip`, verifies **both SHA-256 digests** from `backend/app/model_artifacts.py`, and copies only the 6 required files into the runtime image.
- Both `api` and `web` run as non-root users with `JOBMATCH_ALLOW_DOWNLOAD=0` and Hugging Face offline flags.
- `api` runs **1 worker** (`python -m app.serve`) with ASGI guardrails: max 2 concurrent guarded POSTs (1 document upload, 1 interview at a time), 120 req/min global and 6 interview req/min per process, 30 s body timeout, and pre-parse body limits.

## 4. Verify ARM64 tests and live HTTPS deployment

### 4a. Run the offline backend test suite inside the built ARM64 API image

```bash
docker run --rm --network none \
  -v "$PWD/backend/tests:/app/tests:ro" \
  -v "$PWD/scripts:/app/scripts:ro" \
  -v "$PWD/infra:/app/infra:ro" \
  -v "$PWD/frontend/Dockerfile:/app/frontend/Dockerfile:ro" \
  -e JOBMATCH_TEST_OCR=1 \
  jobmatch-prod-api python -m pytest -q /app/tests
```

*(If the font fixture is missing in the minimal image, mount a host `.ttf` font or run the non-OCR suite first and verify OCR via the live smoke script below.)*

### 4b. Run the synthetic HTTPS smoke test

From the VM or your laptop:

```bash
python scripts/smoke_deployment.py \
  --api-url https://1-2-3-4.sslip.io --ocr
```

This verifies `/ready`, two parallel real NER extractions, exact match score `1.0`, and synthetic PNG/JPEG/scanned-PDF OCR without calling Gemini. To test one live Gemini call after setting `GOOGLE_API_KEY`:

```bash
python scripts/smoke_deployment.py \
  --api-url https://1-2-3-4.sslip.io --ocr --interview
```

### 4c. Manual browser verification (desktop + 320 px mobile)

- Open `https://<JOBMATCH_DOMAIN>` — confirm valid HTTPS lock, green API status pill (`onnx · model ok · OCR bật (cấu hình) · Gemini đã cấu hình`).
- Upload a PDF/image CV → verify preview-only behavior (no auto-match), source highlights, OCR warnings.
- Click **Phân tích gap**, edit chips, navigate to `/interview`, generate questions, edit text/reset and confirm stale results clear.
- Check memory usage with `docker stats --no-stream`.

## 5. Runtime settings reference

| Variable | Production setting |
|---|---|
| `JOBMATCH_DOMAIN` | Public domain for Caddy HTTPS (e.g. `1-2-3-4.sslip.io` or custom domain) |
| `JOBMATCH_ENV` | `production` (default in API image & prod compose) |
| `JOBMATCH_CORS_ORIGINS` | Empty for same-origin Caddy proxy; exact HTTPS origins only if exposing an external frontend |
| `GOOGLE_API_KEY` | Runtime secret for `/interview-prep` (optional; extraction/matching work without it) |
| `JOBMATCH_ENABLE_OCR` | `1` to enable JPG/PNG/scanned-PDF OCR; `0` to disable |
| `JOBMATCH_ALLOW_DOWNLOAD` | Keep `0` (weights baked into image) |
| `JOBMATCH_MAX_CONCURRENT_REQUESTS` | Default/min `2` (preserves parallel CV + JD extraction) |
| `JOBMATCH_REQUESTS_PER_MINUTE` | Default `120` per process |
| `JOBMATCH_INTERVIEW_REQUESTS_PER_MINUTE` | Default `6` per process |
| `JOBMATCH_BODY_TIMEOUT_SECONDS` | Default `30` seconds |

> **Security note:** Quotas are in-memory per process and reset on restart. Set a Gemini API budget/quota cap in Google AI Studio before sharing the public URL widely.

## References

- [OCI Free Tier](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm)
- [OCI Always Free Resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
- [Caddy Automatic HTTPS](https://caddyserver.com/docs/automatic-https)
- [sslip.io Free Wildcard DNS](https://sslip.io/)
