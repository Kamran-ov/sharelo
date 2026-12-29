# Production image for compose.prod.yml. The dev images stay in backend/ and frontend/.
FROM node:22-slim AS web
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS app
WORKDIR /app
# /usr/share/zoneinfo for TZ=Europe/Rome (supercronic's schedule, `date`); not guaranteed by slim.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tzdata \
 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=web /app/dist /app/frontend_dist
# collectstatic only needs settings to import; the key below exists for this one command.
RUN SECRET_KEY=build-only python manage.py collectstatic --noinput
CMD ["gunicorn", "sharelo.wsgi", "--bind", "0.0.0.0:8000", "--workers", "2", "--worker-class", "gthread", "--threads", "4", "--timeout", "120"]

FROM app AS cron
# pg_dump must be at least the server's major version (postgres:17); Debian's own client is 15,
# so it comes from the PostgreSQL apt repository.
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-common ca-certificates curl \
 && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y \
 && apt-get install -y --no-install-recommends postgresql-client-17 \
 && rm -rf /var/lib/apt/lists/*
# rclone copies backups off the server. Version and checksums are in the script; a wrong one stops
# the build (079).
COPY deploy/install-rclone.sh /app/deploy/
RUN /app/deploy/install-rclone.sh
# Literal version and checksums from https://github.com/aptible/supercronic/releases.
# TARGETARCH is set by buildx (amd64 or arm64); any other arch fails the checksum step.
ARG TARGETARCH
ARG SUPERCRONIC_VERSION=v0.2.33
ARG SUPERCRONIC_SHA256_AMD64=feefa310da569c81b99e1027b86b27b51e6ee9ab647747b49099645120cfc671
ARG SUPERCRONIC_SHA256_ARM64=f1f8585c66de020fef494dd636058f99949d108f569fef00016a1c8b9eb145b3
ADD https://github.com/aptible/supercronic/releases/download/${SUPERCRONIC_VERSION}/supercronic-linux-${TARGETARCH} /usr/local/bin/supercronic
RUN case "${TARGETARCH}" in \
      amd64) sha="${SUPERCRONIC_SHA256_AMD64}" ;; \
      arm64) sha="${SUPERCRONIC_SHA256_ARM64}" ;; \
      *) echo "unsupported arch: ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
 && echo "${sha}  /usr/local/bin/supercronic" | sha256sum -c - \
 && chmod +x /usr/local/bin/supercronic
COPY deploy/backup.sh deploy/restore.sh deploy/verify-backup.sh deploy/hc.sh /app/deploy/
COPY deploy/crontab /etc/crontab
# Absolute path (047): as PID 1 supercronic's reaper re-executes os.Args[0], and a bare
# "supercronic" resolves against WORKDIR /app -> "Failed to fork exec", a crash loop.
CMD ["/usr/local/bin/supercronic", "/etc/crontab"]
