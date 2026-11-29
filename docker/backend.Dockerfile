# =============================================================================
# Backend container image: Mandi-to-Market FastAPI API (+ AI assistant + SQLite)
# -----------------------------------------------------------------------------
# What it builds : the "mandi-backend" image that will run as Pods in Amazon EKS
#                  (stored in AWS ECR repository "mandi-backend").
# Build context  : app/backend  (the backend folder is sent to Docker, this file
#                  only says what to do with it)
# Build command  : docker build -f docker/backend.Dockerfile -t mandi-backend:local app/backend
# Run locally    : docker run --rm -p 8000:8000 mandi-backend:local
#                  then open http://localhost:8000/api/health
# =============================================================================

# -----------------------------------------------------------------------------
# 1. Base image
# Official Python image, "slim" variant = Debian with only what Python needs
# (smaller and fewer packages to patch than the full image). The exact version is
# pinned so every build, on a laptop or in GitHub Actions, uses the same Python.
# -----------------------------------------------------------------------------
FROM python:3.14.10-slim

# -----------------------------------------------------------------------------
# 2. Python behaviour inside the container
# PYTHONDONTWRITEBYTECODE : do not write .pyc files (the app files are read-only)
# PYTHONUNBUFFERED        : print logs immediately, so `docker logs` / `kubectl logs`
#                           show them in real time
# PIP_NO_CACHE_DIR        : do not keep pip's download cache inside the image
# PIP_DISABLE_PIP_VERSION_CHECK : no "new pip available" network check
# -----------------------------------------------------------------------------
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# All application files live in /app inside the container.
WORKDIR /app

# -----------------------------------------------------------------------------
# 3. Install Python dependencies FIRST (before copying the code)
# Docker caches each step. requirements.txt changes rarely, so this slow step is
# reused from cache when only our code changes, which makes rebuilds fast.
# --only-binary=:all: installs ready-made wheels only (no compiler needed in the
# image), the same way the packages were tested locally.
# -----------------------------------------------------------------------------
COPY requirements.txt .
RUN pip install --only-binary=:all: -r requirements.txt

# -----------------------------------------------------------------------------
# 4. Create a non-root user to run the API
# By default containers run as root. A fixed numeric ID (10001) lets Kubernetes
# check "runAsNonRoot" later. The user has no home directory and no login shell.
# -----------------------------------------------------------------------------
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin mandi

# -----------------------------------------------------------------------------
# 5. Copy only what the running API needs
#   src/   : FastAPI app, analytics, KPIs and configuration
#   agent/ : AI assistant (read-only SQL tools + optional OpenRouter client)
#   data/processed/mandi_market.db : the validated SQLite database (decision D1:
#            the database is packaged READ-ONLY inside the image)
# Not copied: raw data, tests, scripts, sql/ (only needed to rebuild the database
# or for development; see backend.Dockerfile.dockerignore).
# The files stay owned by root, so the "mandi" user can read but NOT change them.
# -----------------------------------------------------------------------------
COPY src/ ./src/
COPY agent/ ./agent/
COPY data/processed/mandi_market.db ./data/processed/mandi_market.db

# From here on, everything runs as the non-root user.
USER 10001

# -----------------------------------------------------------------------------
# 6. Network port
# Documents that the API listens on port 8000. (Publishing it to the host is done
# with `docker run -p` or, in Kubernetes, by the backend Service.)
# -----------------------------------------------------------------------------
EXPOSE 8000

# -----------------------------------------------------------------------------
# 7. Health check (used by Docker / Docker Compose)
# Every 30 s Docker calls /api/health and marks the container "unhealthy" unless
# the response says the database is "healthy". Kubernetes ignores this and uses its
# own readiness/liveness probes on the same URL (added in the Deployment later).
# -----------------------------------------------------------------------------
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; b=urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).read(); sys.exit(0 if b'\"status\":\"healthy\"' in b else 1)"

# -----------------------------------------------------------------------------
# 8. Start command
# uvicorn runs the FastAPI object "app" from src/api/__init__.py.
# --host 0.0.0.0 : listen on all container interfaces (required so traffic from
#                  outside the container, e.g. the Kubernetes Service, can reach it)
# --workers 1    : one process (~285 MB RAM); scale with more Pods instead
# Optional settings come from environment variables at run time, never from the
# image: OPENROUTER_API_KEY (Kubernetes Secret), OPENROUTER_MODEL (ConfigMap).
# -----------------------------------------------------------------------------
CMD ["uvicorn", "src.api:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
