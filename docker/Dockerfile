# Dockerfile for the iExec CV iApp.
#
# This image is what would be deployed on iExec via:
#   iexec app init
#   docker build -t <namespace>/iexec-cv-poc:latest -f docker/Dockerfile .
#   docker push <namespace>/iexec-cv-poc:latest
#   iexec app deploy
#
# In a TEE-enabled deployment the build is wrapped by Scone (sconectl) or
# Gramine to produce an enclave-bound image whose MRENCLAVE is the value
# referenced by `APP_MRENCLAVE` in src/tee_runtime.py.

FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    IEXEC_IN=/iexec_in \
    IEXEC_OUT=/iexec_out

# System deps needed by Pillow.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libjpeg62-turbo \
        zlib1g \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps first for cache-friendly layers.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application code.
COPY src/ ./src/

# Pre-create the iExec I/O mountpoints — the worker mounts host volumes
# here at runtime.
RUN mkdir -p /iexec_in /iexec_out /app/weights

# The iExec convention is that the entrypoint reads $IEXEC_IN and writes
# $IEXEC_OUT/{result.json, computed.json}.
ENTRYPOINT ["python", "-m", "src.iapp"]
