# syntax=docker/dockerfile:1.7
FROM python:3.12.14-slim-bookworm@sha256:a116514e19457bcb7af7efe9c3dd0b9b71e85b317694e7882a1c52aa15a78134

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src

# SEC-02: the pinned base image predates Debian's bookworm-security fix for
# libpcre2-8-0 (CVE-2026-86145, CVE-2026-89161 fixed in 10.42-1+deb12u1, which
# DSA-6530-1 superseded with 10.42-1+deb12u2; the mirror no longer serves u1) --
# upstream python:3.12.14-slim-bookworm has not yet been rebuilt with it.
# Pinning the exact patched version (never a broad `apt-get upgrade`) keeps
# the base image itself as the reproducibility anchor while still failing
# the build closed if that exact patched version ever becomes unavailable.
# perl-base (Essential; CVE-2026-13221, -42496, -8376 critical, -42497, -48962,
# -57432, -57433 high) is fixed in 5.36.0-7+deb12u4 on bookworm-security; the
# base image ships deb12u3. Same exact-pin rule.
# OpenSSL (CVE-2026-84782) is fixed in 3.0.22-1~deb12u2 on
# bookworm-security. Pin both the shared library and CLI to that security build.
# CI recovery (2026-12): the base still ships apt 2.6.1 (CVE-2026-109518, fixed in
# 2.6.2), linux-pam 1.5.2-6+deb12u2 (CVE-2025-6020, fixed in deb12u3), libzstd1
# 1.5.4+dfsg2-5 (CVE-2026-124851, fixed in deb12u1) and zlib1g 1:1.2.13.dfsg-1
# (CVE-2026-85091, fixed in deb12u1). Same exact-pin rule; the build fails closed
# if a pinned security build is withdrawn, and the scan threshold is unchanged.
# CI recovery (2026-12-10): util-linux 2.38.1-5+deb12u3 (CVE-2026-53613, fixed in
# deb12u4) and glibc 2.36-9+deb12u14 (CVE-2026-136270, fixed in deb12u15). Same
# exact-pin rule; the scan threshold is unchanged.
# CI recovery (2026-12-16): shadow 1:4.13+dfsg1-1+deb12u2 (login, passwd;
# CVE-2026-150246) is fixed in 1:4.13.1+dfsg1-0+deb12u1. Same exact-pin rule; the
# scan threshold is unchanged.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends \
        libpcre2-8-0=10.42-1+deb12u2 \
        perl-base=5.36.0-7+deb12u4 \
        libssl3=3.0.22-1~deb12u2 \
        openssl=3.0.22-1~deb12u2 \
        apt=2.6.2 \
        libapt-pkg6.0=2.6.2 \
        libpam0g=1.5.2-6+deb12u3 \
        libpam-modules=1.5.2-6+deb12u3 \
        libpam-modules-bin=1.5.2-6+deb12u3 \
        libpam-runtime=1.5.2-6+deb12u3 \
        libzstd1=1.5.4+dfsg2-5+deb12u1 \
        zlib1g=1:1.2.13.dfsg-1+deb12u1 \
        bsdutils=1:2.38.1-5+deb12u4 \
        libblkid1=2.38.1-5+deb12u4 \
        libmount1=2.38.1-5+deb12u4 \
        libsmartcols1=2.38.1-5+deb12u4 \
        libuuid1=2.38.1-5+deb12u4 \
        mount=2.38.1-5+deb12u4 \
        util-linux=2.38.1-5+deb12u4 \
        util-linux-extra=2.38.1-5+deb12u4 \
        libc-bin=2.36-9+deb12u15 \
        libc6=2.36-9+deb12u15 \
        login=1:4.13.1+dfsg1-0+deb12u1 \
        passwd=1:4.13.1+dfsg1-0+deb12u1 \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 tradeplatform \
    && useradd --uid 10001 --gid 10001 --no-log-init --home-dir /app \
        --shell /usr/sbin/nologin tradeplatform

COPY requirements-runtime.txt /tmp/requirements-runtime.txt
RUN python -m pip install --no-deps --requirement /tmp/requirements-runtime.txt \
    && python -m pip check \
    && rm /tmp/requirements-runtime.txt

WORKDIR /app
COPY --chown=10001:10001 src ./src

USER 10001:10001
EXPOSE 8000

# Liveness only: cheap process health, never a database round trip.
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2).read()"]

# Serves the canonical runtime composition root (trade_platform.runtime_app), not the
# unconfigured trade_platform.api:app default. This factory reads TRADE_PLATFORM_ENVIRONMENT
# and POSTGRES_DSN and fails closed for paper/production if PostgreSQL is missing or
# unreachable -- see src/trade_platform/runtime_app.py and
# docs/MODULE_3C_POSTGRES_RUNTIME_WIRING.md.
CMD ["python", "-m", "uvicorn", "trade_platform.runtime_app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
