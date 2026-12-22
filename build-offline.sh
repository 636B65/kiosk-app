#!/usr/bin/env bash
#
# build-offline.sh — Build the kiosk images on an INTERNET-CONNECTED machine and
# bundle everything needed to deploy into ONE archive for an air-gapped target.
#
# Run:  ./build-offline.sh [amd64|arm64] [--include-data]
#   arch        defaults to the local machine's architecture.
#   --include-data  create a consistent SQLite seed for first deployment; an
#                   existing target database is never overwritten.
#
# Output: ./offline/kiosk-app.tar.gz
#   Contains (under kiosk-app/):
#     docker-compose.yml        deploy-offline.sh
#     kiosk-backend.tar.gz      kiosk-frontend.tar.gz
#     SHA256SUMS                scripts/offline.py
#     [seed/kiosk.db  only with --include-data; never includes the PIN pepper]
#
#   On the target:
#     Copy kiosk-app.tar.gz to the target, then run (from this repo checkout):
#       ./deploy-offline.sh kiosk-app.tar.gz
#     ...or unpack manually and run from inside:
#       tar -xzf kiosk-app.tar.gz && cd kiosk-app && ./deploy-offline.sh
#
# NOTE on cross-arch builds (arm64 on an amd64 machine, etc.):
#   buildx needs QEMU emulation enabled on this machine, e.g.:
#     docker run --rm --privileged tonistiigi/binfmt --install all
#
set -euo pipefail

cd "$(dirname "$0")"

OUT="$(uname -m)"
INCLUDE_DATA=0
for arg in "$@"; do
  case "$arg" in
    --include-data) INCLUDE_DATA=1 ;;
    amd64|x86_64)   OUT="amd64" ;;
    arm64|aarch64)  OUT="arm64" ;;
    *) echo "Unknown option/arch: $arg" >&2; exit 1 ;;
  esac
done

case "$OUT" in
  amd64) PLATFORM="linux/amd64" ;;
  arm64) PLATFORM="linux/arm64" ;;
  *)
    echo "Unknown platform: $OUT" >&2
    echo "Usage: $0 [amd64|arm64] [--include-data]" >&2
    exit 1
    ;;
esac

if [ "$INCLUDE_DATA" = 1 ]; then
  command -v python3 >/dev/null || { echo "Python 3 is required with --include-data" >&2; exit 1; }
  [ -f data/kiosk.db ] || { echo "--include-data needs data/kiosk.db" >&2; exit 1; }
fi

# An optional database seed and the archive containing it are private.
umask 077
WORK="offline/.work"
BUNDLE="$WORK/kiosk-app"
rm -rf offline
mkdir -p "$BUNDLE/scripts"
trap 'rm -rf -- "$WORK"' EXIT

echo "==> Building for $PLATFORM (target arch: $OUT)"

# Output straight to a loadable tarball so cross-arch builds also work. The tags
# are the image names in docker-compose.yml: without them "docker load" on the
# target leaves nameless images that Compose cannot start.
APP_VERSION="$(git describe --tags --always 2>/dev/null | sed 's/^v//' || echo dev)"
GIT_COMMIT="$(git rev-parse HEAD 2>/dev/null || true)"
docker buildx build \
  --platform "$PLATFORM" \
  --tag kiosk/backend:latest \
  --output type=docker,dest="$BUNDLE/kiosk-backend.tar" \
  --build-context repo=. \
  --build-arg APP_VERSION="${APP_VERSION:-dev}" \
  --build-arg GIT_COMMIT="$GIT_COMMIT" \
  ./backend
gzip -f "$BUNDLE/kiosk-backend.tar"

docker buildx build \
  --platform "$PLATFORM" \
  --tag kiosk/frontend:latest \
  --output type=docker,dest="$BUNDLE/kiosk-frontend.tar" \
  --build-context repo=. \
  --build-arg APP_VERSION="${APP_VERSION:-dev}" \
  --build-arg GIT_COMMIT="$GIT_COMMIT" \
  ./frontend
gzip -f "$BUNDLE/kiosk-frontend.tar"

echo "==> Bundling deployment files"
cp docker-compose.yml deploy-offline.sh "$BUNDLE/"
cp scripts/offline.py "$BUNDLE/scripts/"

FILES=(kiosk-backend.tar.gz kiosk-frontend.tar.gz docker-compose.yml deploy-offline.sh scripts/offline.py)

if [ "$INCLUDE_DATA" = 1 ]; then
  echo "==> Creating consistent SQLite seed (first deployment only)"
  mkdir -p "$BUNDLE/seed"
  python3 scripts/offline.py backup data/kiosk.db "$BUNDLE/seed/kiosk.db"
  FILES+=(seed/kiosk.db)
  if [ "$(python3 scripts/offline.py has-pins "$BUNDLE/seed/kiosk.db")" = 1 ]; then
    echo "!! Seed has enrolled PINs. Transfer the original PIN_PEPPER or pin_pepper.key separately and securely." >&2
  fi
fi

echo "==> Checksums"
( cd "$BUNDLE" && sha256sum "${FILES[@]}" > SHA256SUMS )

echo "==> Creating archive"
tar -C "$WORK" -czf "offline/kiosk-app.tar.gz" kiosk-app
rm -rf "$WORK"

echo
echo "Done: offline/kiosk-app.tar.gz"
echo
echo "Ship this single file to the target, then on the target:"
echo "    ./deploy-offline.sh kiosk-app.tar.gz"
echo "  or manually:"
echo "    tar -xzf kiosk-app.tar.gz && cd kiosk-app && ./deploy-offline.sh"
