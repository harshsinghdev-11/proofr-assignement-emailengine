#!/usr/bin/env bash
# Install Reacher check-if-email-exists CLI (Linux binary) for WSL / Linux.
set -euo pipefail

VERSION="${REACHER_VERSION:-0.11.7}"
INSTALL_DIR="${REACHER_INSTALL_DIR:-$HOME/.founder-finder/reacher}"
ARCH="$(uname -m)"
case "$ARCH" in
  x86_64) TARGET="x86_64-unknown-linux-gnu" ;;
  aarch64) TARGET="aarch64-unknown-linux-gnu" ;;
  *)
    echo "Unsupported arch: $ARCH (build from source with Rust)" >&2
    exit 1
    ;;
esac

ASSET="check_if_email_exists-${TARGET}.tar.gz"
URL="https://github.com/reacherhq/check-if-email-exists/releases/download/v${VERSION}/${ASSET}"

mkdir -p "$INSTALL_DIR"
tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT

echo "Downloading $URL"
curl -fsSL "$URL" -o "$tmpdir/asset.tar.gz"
tar -xzf "$tmpdir/asset.tar.gz" -C "$tmpdir"
bin="$(find "$tmpdir" -name check_if_email_exists -type f | head -n 1)"
if [[ -z "$bin" ]]; then
  echo "Binary not found in archive" >&2
  exit 1
fi
install -m 0755 "$bin" "$INSTALL_DIR/check_if_email_exists"
echo "Installed: $INSTALL_DIR/check_if_email_exists"
"$INSTALL_DIR/check_if_email_exists" --version || true