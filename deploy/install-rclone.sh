#!/bin/sh
# Installs the one rclone version this project uses (ticket 079): in the cron image (Dockerfile),
# in CI and in a cloud session, so the tests run the program the server runs. Needs root, curl, dpkg.
#   install-rclone.sh [amd64|arm64]     default: the architecture of this system
# Debian's own package is too old: 1.60 logs a 501 for every file it copies to Cloudflare R2.
# New version: take both values from https://downloads.rclone.org/v<version>/SHA256SUMS (the .deb).
set -eu
version=1.76.1
sha256_amd64=4518e2fe43af85d241153f03e85e0fc16f52d89c07425fc500cfa23b8b59d108
sha256_arm64=9265560cfed1f2aad3f1db645cc807df1d635e7d0db276343f1f5d3dd94b9163

fail() {
  echo "install-rclone.sh: $1; nothing installed" >&2
  exit 1
}

arch=${1:-$(dpkg --print-architecture)}
case "$arch" in
  amd64) sha256=$sha256_amd64 ;;
  arm64) sha256=$sha256_arm64 ;;
  *) fail "no checksum for the architecture $arch" ;;
esac

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
deb="$work/rclone.deb"
curl -fsSL --retry 3 --max-time 300 -o "$deb" \
  "https://github.com/rclone/rclone/releases/download/v$version/rclone-v$version-linux-$arch.deb" ||
  fail "the download of rclone $version failed"
echo "$sha256  $deb" | sha256sum -c - >/dev/null 2>&1 ||
  fail "the download does not have the expected SHA-256"
dpkg -i "$deb"
