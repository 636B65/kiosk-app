#!/usr/bin/env bash
#
# Deploy an air-gapped bundle from this checkout, or run this script inside
# an already-unpacked new bundle. Requires Docker Engine, Compose and Python 3.
# Usage: ./deploy-offline.sh [kiosk-app.tar.gz] [--no-verify]
set -euo pipefail

CALLER_DIR="$PWD"
cd "$(dirname "$0")"
HELPER="$PWD/scripts/offline.py"
TARGET="$PWD/kiosk-app"
VERIFY=1
ARCHIVE=""
STAGE=""
for arg in "$@"; do
  case "$arg" in
    --no-verify) VERIFY=0 ;;
    /*.tar.gz)   ARCHIVE="$arg" ;;
    *.tar.gz)    ARCHIVE="$CALLER_DIR/$arg" ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

die() { echo "$*" >&2; exit 1; }
cleanup() { if [ -n "$STAGE" ]; then rm -rf -- "$STAGE"; fi; }
trap cleanup EXIT
command -v python3 >/dev/null || die "Python 3 is required on the offline host."
[ -f "$HELPER" ] || die "Missing scripts/offline.py. Use a current checkout or complete bundle."

if [ -z "$ARCHIVE" ] && [ -f docker-compose.yml ] && [ -f kiosk-backend.tar.gz ]; then
  echo "==> Running from inside $PWD (already unpacked)"
  TARGET="$PWD"
  BUNDLE="$PWD"
else
  if [ -z "$ARCHIVE" ]; then
    if [ -f offline/kiosk-app.tar.gz ]; then
      ARCHIVE="$PWD/offline/kiosk-app.tar.gz"
    else
      ARCHIVE="$PWD/kiosk-app.tar.gz"
    fi
  fi
  [ -f "$ARCHIVE" ] || die "Cannot find bundle: $ARCHIVE"
  STAGE="$(mktemp -d "$PWD/.offline-stage.XXXXXXXX")"
  BUNDLE="$STAGE"
  echo "==> Staging $ARCHIVE"
  (umask 077; python3 "$HELPER" unpack "$ARCHIVE" "$BUNDLE")
fi

echo "==> Checking bundle"
STAGED=0
[ -z "$STAGE" ] || STAGED=1
python3 "$HELPER" verify "$BUNDLE" "$VERIFY" "$STAGED"
SEED="$(python3 "$HELPER" seed "$BUNDLE" "$VERIFY")"

# Only check for a separately transferred key when installing seed data,
# not for a normal update to an already-running installation.
if [ -n "$SEED" ] && { [ ! -f "$TARGET/data/kiosk.db" ] || [ "$BUNDLE/$SEED" = "$TARGET/data/kiosk.db" ]; }; then
  if [ "$(python3 "$HELPER" has-pins "$BUNDLE/$SEED")" = 1 ]; then
    # Resolve Compose's actual PIN_PEPPER (including .env), without printing
    # the resolved config. A configured env secret takes precedence.
    compose_env=()
    if [ -f "$TARGET/.env" ]; then compose_env=(--env-file "$TARGET/.env"); fi
    configured="$(cd "$BUNDLE"; docker compose "${compose_env[@]}" -f "$BUNDLE/docker-compose.yml" config --format json \
      | python3 "$HELPER" compose-key-available)"
    if [ "$configured" != 1 ] && [ "$(python3 "$HELPER" key-available "$TARGET/data/pin_pepper.key")" != 1 ]; then
      die "Seed database has enrolled PINs. Transfer the original PIN_PEPPER or data/pin_pepper.key separately before deploying."
    fi
  fi
fi

if [ -f "$TARGET/data/kiosk.db" ]; then
  echo "==> Backing up live database"
  mkdir -p "$TARGET/data/backups"
  backup="$(mktemp "$TARGET/data/backups/kiosk.db.$(date +%Y%m%d-%H%M%S).XXXXXX.bak")"
  if ! python3 "$HELPER" backup "$TARGET/data/kiosk.db" "$backup"; then
    rm -f -- "$backup"
    die "Could not back up the live database."
  fi
  echo "    saved to $backup"
fi

echo "==> Loading images"
docker load -i "$BUNDLE/kiosk-backend.tar.gz"
docker load -i "$BUNDLE/kiosk-frontend.tar.gz"

if [ -n "$STAGE" ]; then
  echo "==> Installing files; leaving existing data/ and TLS files in place"
  mkdir -p "$TARGET"
  if [ "$VERIFY" = 1 ]; then
    python3 "$HELPER" deployed-manifest "$BUNDLE" > "$BUNDLE/.installed-checksums"
  fi
  for name in kiosk-backend.tar.gz kiosk-frontend.tar.gz docker-compose.yml deploy-offline.sh scripts/offline.py; do
    if [ -f "$BUNDLE/$name" ]; then
      mkdir -p "$(dirname "$TARGET/$name")"
      if [ "$name" = deploy-offline.sh ]; then chmod u+x "$BUNDLE/$name"; fi
      mv -fT -- "$BUNDLE/$name" "$TARGET/$name"
    fi
  done
  if [ "$VERIFY" = 1 ]; then
    mv -fT -- "$BUNDLE/.installed-checksums" "$TARGET/SHA256SUMS"
  fi
fi
if [ -n "$SEED" ] && [ ! -e "$TARGET/data/kiosk.db" ]; then
  mkdir -p "$TARGET/data"
  # Install atomically without replacing a DB that appeared in the meantime.
  python3 "$HELPER" install-seed "$BUNDLE/$SEED" "$TARGET/data/kiosk.db"
fi

cd "$TARGET"
echo "==> Starting services"
# Only the images loaded above: an offline target can neither build nor pull.
docker compose up -d --force-recreate --no-build --pull never

echo "==> Status"
docker compose ps

echo
echo "Kiosk is running offline."
echo "  Customer: https://<this-machine>"
echo "  Admin:    https://<this-machine>/#admin"
echo
echo "TLS uses a self-signed certificate (browser will warn) generated on first"
echo "start in ./data/tls/. To use your own certificate, replace server.crt and"
echo "server.key there and restart the frontend: docker compose restart frontend"
