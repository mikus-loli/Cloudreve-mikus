# syntax=docker/dockerfile:1
#
# Multi-stage build for the Pro (cracked) edition of Cloudreve 4.20.0.
#
# The official Pro edition ships no separate closed-source repository: the
# official demo site runs the same open-source code with IsPro=true and the
# frontend packaged as "cloudreve-frontend-pro". This image reproduces that
# crack and additionally applies the Pan feature patches (Baidu Netdisk,
# multi-policy, events, SSO, share permissions, VAS, audit fixes).
#
# Stage 1 builds the patched frontend and produces the deterministic
# assets.zip that the backend embeds.
# Stage 2 builds the patched backend with the frontend embedded.
# Stage 3 is a small Alpine runtime image running as an unprivileged user.
#
# Upstream references are pinned so CI and local builds use the same source.
# The patches in ./patches are the complete source difference from upstream.

ARG NODE_IMAGE=node:24-bookworm-slim
ARG GO_IMAGE=golang:1.26.5-alpine
ARG RUNTIME_IMAGE=alpine:3.23

# ---------------------------------------------------------------------------
# Frontend build
# ---------------------------------------------------------------------------
FROM ${NODE_IMAGE} AS frontend-builder

ARG APP_VERSION=4.20.0
ARG FRONTEND_REPO=https://github.com/cloudreve/frontend.git
ARG FRONTEND_REF=092c1f54dfbead46213fc7d389283d8528779fc9
ARG NPM_REGISTRY=https://registry.npmjs.org/

ENV NODE_OPTIONS=--max-old-space-size=4096
WORKDIR /src

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git python3 \
    && rm -rf /var/lib/apt/lists/*

COPY patches /patches
COPY scripts/package-assets.py /usr/local/bin/package-assets.py

RUN git init -q \
    && git remote add origin "${FRONTEND_REPO}" \
    && git fetch --depth 1 origin "${FRONTEND_REF}" \
    && git checkout -q FETCH_HEAD

RUN set -eux; \
    for patch in \
        cloudreve-4.20.0-baidu-frontend.patch \
        cloudreve-4.20.0-pro-multipolicy-frontend.patch \
        cloudreve-4.20.0-pro-events-frontend.patch \
        cloudreve-4.20.0-pro-sso-frontend.patch \
        cloudreve-4.20.0-pro-share-frontend.patch \
        cloudreve-4.20.0-pro-vas-frontend.patch \
        cloudreve-4.20.0-pro-audit-frontend.patch \
        cloudreve-4.20.0-frontend-lockfile.patch \
        cloudreve-4.20.0-pro-lb-email-frontend.patch \
        cloudreve-4.20.0-pro-remaining-frontend.patch; \
    do \
        git apply --whitespace=nowarn "/patches/${patch}"; \
    done

RUN npm ci --legacy-peer-deps --no-audit --no-fund --registry="${NPM_REGISTRY}" \
    && npm run build \
    && test -f build/index.html \
    && python3 /usr/local/bin/package-assets.py \
        --build-dir build \
        --output /out/assets.zip \
        --name cloudreve-frontend-pro \
        --version "${APP_VERSION}"

# ---------------------------------------------------------------------------
# Backend build
# ---------------------------------------------------------------------------
FROM ${GO_IMAGE} AS backend-builder

ARG APP_VERSION=4.20.0
ARG LAST_COMMIT=pro
ARG BACKEND_REPO=https://github.com/cloudreve/Cloudreve.git
ARG BACKEND_REF=4ed77c12b03fc4bba6b42cc06b941e35166aa2ad

WORKDIR /src

RUN apk add --no-cache ca-certificates git

COPY patches /patches

RUN git init -q \
    && git remote add origin "${BACKEND_REPO}" \
    && git fetch --depth 1 origin "${BACKEND_REF}" \
    && git checkout -q FETCH_HEAD

RUN set -eux; \
    for patch in \
        cloudreve-4.20.0-baidu-backend.patch \
        cloudreve-4.20.0-pro-multipolicy-backend.patch \
        cloudreve-4.20.0-pro-events-backend.patch \
        cloudreve-4.20.0-pro-sso-backend.patch \
        cloudreve-4.20.0-pro-share-backend.patch \
        cloudreve-4.20.0-pro-vas-backend.patch \
        cloudreve-4.20.0-pro-audit-backend.patch \
        cloudreve-4.20.0-pro-lb-email-backend.patch \
        cloudreve-4.20.0-pro-remaining-backend.patch; \
    do \
        git apply --whitespace=nowarn "/patches/${patch}"; \
    done

COPY --from=frontend-builder /out/assets.zip application/statics/assets.zip

RUN CGO_ENABLED=0 go build -trimpath -buildvcs=false \
    -ldflags "-s -w \
        -X github.com/cloudreve/Cloudreve/v4/application/constants.BackendVersion=${APP_VERSION} \
        -X github.com/cloudreve/Cloudreve/v4/application/constants.LastCommit=${LAST_COMMIT} \
        -X github.com/cloudreve/Cloudreve/v4/application/constants.IsPro=true" \
    -o /out/cloudreve .

# ---------------------------------------------------------------------------
# Runtime
# ---------------------------------------------------------------------------
FROM ${RUNTIME_IMAGE} AS runtime

ARG APP_VERSION=4.20.0
ARG LAST_COMMIT=pro

LABEL org.opencontainers.image.title="Cloudreve Pro (cracked)" \
      org.opencontainers.image.description="Cloudreve 4.20.0 Pro (cracked, IsPro=true) with Pan-equivalent extensions (Baidu Netdisk, multi-policy, events, SSO, share permissions, VAS)" \
      org.opencontainers.image.source="https://github.com/mikus-loli/cloudreve-pro" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${LAST_COMMIT}" \
      org.opencontainers.image.licenses="GPL-3.0-only"

RUN apk add --no-cache ca-certificates tzdata \
    && addgroup -S -g 1000 cloudreve \
    && adduser -S -D -H -u 1000 -G cloudreve -h /cloudreve cloudreve

WORKDIR /cloudreve

COPY --from=backend-builder /out/cloudreve /cloudreve/cloudreve

RUN mkdir -p /cloudreve/data \
    && chown -R cloudreve:cloudreve /cloudreve

ENV TZ=Asia/Shanghai

USER cloudreve
EXPOSE 5215
VOLUME ["/cloudreve/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:5215/api/v4/site/ping || exit 1

ENTRYPOINT ["/cloudreve/cloudreve"]
CMD ["server"]
