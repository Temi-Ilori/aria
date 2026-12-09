# syntax=docker/dockerfile:1.12
#
# One Dockerfile, three images. Pick one with --target:
#
#   docker build --target dashboard  -t aria-dashboard  .
#   docker build --target trader     -t aria-trader     .
#   docker build --target backtester -t aria-backtester .
#
# Stages:
#   base            pinned Python + non-root user, shared by everything
#   deps-dashboard  builds /opt/venv with only the dashboard's packages
#   deps-trader     builds /opt/venv with the trader/backtester packages
#   dashboard       final: gunicorn serving the read-only web app
#   trader          final: one trading pass, then exit (CronJob)
#   backtester      final: backtest CLI (one-off Job)
#
# Final images copy only the finished virtualenv from a deps stage, so pip's
# cache and build leftovers never ship.

# Exact version for humans, digest so the bytes can never change under us.
# The digest is a multi-arch index: Docker picks the amd64 or arm64 variant.
ARG PYTHON_IMAGE=python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

# ---------------------------------------------------------------- base
FROM ${PYTHON_IMAGE} AS base

# PYTHONDONTWRITEBYTECODE: don't write .pyc at runtime (code is read-only).
# PYTHONUNBUFFERED: log lines reach `docker logs` immediately.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PATH=/opt/venv/bin:$PATH

# Numeric UID/GID so Kubernetes can verify runAsNonRoot.
RUN groupadd --system --gid 10001 aria \
 && useradd --system --uid 10001 --gid 10001 --no-create-home \
            --shell /usr/sbin/nologin aria

WORKDIR /app

LABEL org.opencontainers.image.source="https://github.com/Temi-Ilori/aria" \
      org.opencontainers.image.licenses="NOASSERTION"

# ---------------------------------------------------------------- deps
# Requirement files are copied before any code, so editing a .py file
# reuses the cached (slow) install layer.
FROM base AS deps-dashboard
COPY requirements/ requirements/
COPY constraints.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m venv /opt/venv \
 && pip install -r requirements/dashboard.txt -c constraints.txt

FROM base AS deps-trader
COPY requirements/ requirements/
COPY constraints.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m venv /opt/venv \
 && pip install -r requirements/trader.txt -c constraints.txt

# ---------------------------------------------------------------- trader
FROM base AS trader
LABEL org.opencontainers.image.title="aria-trader" \
      org.opencontainers.image.description="ARIA trader: one paper-trading pass, then exit"
COPY --from=deps-trader /opt/venv /opt/venv
# Code is owned by root and only readable by the app user.
COPY config.yaml ./
COPY trader/ trader/
# Precompile now, since the app can't write .pyc files at runtime.
RUN python -m compileall -q trader
USER 10001:10001
CMD ["python", "-m", "trader.run_once"]

# ---------------------------------------------------------------- backtester
FROM trader AS backtester
LABEL org.opencontainers.image.title="aria-backtester" \
      org.opencontainers.image.description="ARIA backtester (results saved to Postgres)"
USER root
COPY backtest/ backtest/
RUN python -m compileall -q backtest
USER 10001:10001
# Arguments after the image name go straight to the CLI, e.g.
#   docker run aria-backtester --symbol SPY --years 2
ENTRYPOINT ["python", "-m", "backtest.run"]
CMD []

# ---------------------------------------------------------------- dashboard
FROM base AS dashboard
LABEL org.opencontainers.image.title="aria-dashboard" \
      org.opencontainers.image.description="ARIA read-only dashboard"
COPY --from=deps-dashboard /opt/venv /opt/venv
COPY config.yaml gunicorn.conf.py ./
COPY trader/ trader/
COPY dashboard/ dashboard/
RUN python -m compileall -q trader dashboard
USER 10001:10001
EXPOSE 8000
# Used by `docker run` and compose. Kubernetes ignores HEALTHCHECK and uses
# its own probes against the same /healthz endpoint. The slim image has no
# curl, so Python's stdlib does the request.
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
CMD ["gunicorn", "--config", "gunicorn.conf.py", "dashboard.app:create_app()"]
