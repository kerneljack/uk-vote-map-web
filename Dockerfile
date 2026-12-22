# uk-vote-map: two images from one file (digest-pinned bases, non-root, read-only at run time).
#
#   web    the image you RUN. Nginx (unprivileged, HTTPS on port 8443) serving the static site. It contains no Python, no Node and no
#          data: the generated map data is mounted into it (docker-compose.yml), so the monthly refresh never needs a rebuild.
#   tools  Python with the hash-pinned packages, for REBUILDING the data and running the tests, so nothing has to be installed
#          on the host. It is run with no network and as your own user (docker-compose.yml, profile "tools").
#
# Build:
#   docker compose build web
#   docker compose --profile tools build tools
#
# Both base images are pinned by DIGEST (the multi-architecture index digests that Docker Hub listed for these tags, confirmed
# through the registry API on 2026-12-18; the nginx image comes from NGINX's current Docker Hub namespace: the older one is archived, see tests/test_docker.py), so a changed or re-pushed tag cannot change
# what is built. The price: security fixes in the base images arrive only when the digests are bumped. To bump, on the machine that builds:
#   docker pull <image:tag> && docker image inspect --format '{{index .RepoDigests 0}}' <image:tag>
# then change the two lines below, the defaults in docker-compose.yml and tests/test_docker.py together, and scan with
# scripts/scan-image.sh.
ARG TOOLS_IMAGE=python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ARG WEB_IMAGE=nginx/nginx-unprivileged:1.30.9-alpine-slim@sha256:2f4941bde3c236817a85477f838e0a327cca4f221a20d01bcd49d5b34153636f

# ---------------------------------------------------------------------------------------------
FROM ${TOOLS_IMAGE} AS tools
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src
WORKDIR /app
# The only install: exact versions AND hashes (pip refuses anything that differs), binary wheels only (no code is built here).
COPY requirements.txt ./
RUN python -m pip install --disable-pip-version-check --no-cache-dir --require-hashes --only-binary=:all: -r requirements.txt
# pip bundles its own certifi, msgpack and urllib3 (flagged by Trivy) and nothing needs it after this point: remove it.
RUN python -m pip uninstall -y pip
# Only what the tools need. The downloaded sources (data/) and the generated site/data are never copied (see .dockerignore).
COPY src ./src
COPY tests ./tests
COPY scripts ./scripts
COPY site ./site
COPY deploy ./deploy
COPY ATTRIBUTION.md README.md ./
# A failing test stops the build, so a broken commit cannot become an image. No network: the tests only use local files.
RUN --network=none IN_IMAGE_BUILD=1 python -m unittest discover -s tests
CMD ["python", "-m", "votemap.cli", "--help"]

# ---------------------------------------------------------------------------------------------
FROM ${WEB_IMAGE} AS web
COPY deploy/nginx-docker.conf /etc/nginx/conf.d/default.conf
# The static site: page, styles, scripts and the vendored MapLibre. NO data: that is mounted at /srv/site (docker-compose.yml)
# and served as /data/ (deploy/nginx-docker.conf).
COPY site/ /usr/share/nginx/html/
# A mistake in the config fails the BUILD, not the first start. `nginx -t` also loads the certificate files, which only exist at
# run time (they are mounted), so the check runs on a copy of the same file with the two certificate lines removed. The grep
# proves the check really reads that copy; a missing or unreadable certificate is reported when the container starts.
RUN set -eu; \
    sed -e '/ssl_certificate/d' -e 's/listen 8443 ssl;/listen 8443;/' /etc/nginx/conf.d/default.conf > /tmp/check.conf; \
    sed 's|include /etc/nginx/conf.d/\*.conf;|include /tmp/check.conf;|' /etc/nginx/nginx.conf > /tmp/check-main.conf; \
    grep -q 'include /tmp/check.conf;' /tmp/check-main.conf; \
    nginx -t -c /tmp/check-main.conf; \
    rm -f /tmp/check.conf /tmp/check-main.conf
# The base image already runs as this non-root user; it is repeated here so a test can prove it.
USER 101
EXPOSE 8443
