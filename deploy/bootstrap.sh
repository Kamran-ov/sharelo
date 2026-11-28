#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 24.04 server; safe to run again (each step checks first).
# Usage: curl -fsSL https://raw.githubusercontent.com/Kamran-ov/sharelo/main/deploy/bootstrap.sh | sudo bash
# or, from a clone: sudo deploy/bootstrap.sh. See docs/deploy.md.
set -euo pipefail

SHARELO_REPO=${SHARELO_REPO:-https://github.com/Kamran-ov/sharelo.git}
SHARELO_DIR=${SHARELO_DIR:-/opt/sharelo}
DEPLOY_BRANCH=${DEPLOY_BRANCH:-main}

if [ "$(id -u)" != "0" ]; then
  echo "bootstrap.sh: run with sudo" >&2
  exit 1
fi
export DEBIAN_FRONTEND=noninteractive

if ! docker compose version >/dev/null 2>&1; then
  echo "== Installing Docker Engine and the compose plugin (Docker's apt repository)"
  apt-get update -q
  apt-get install -y -q ca-certificates curl
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  # shellcheck source=/dev/null
  codename=$(. /etc/os-release && echo "$VERSION_CODENAME")
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $codename stable" \
    >/etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker

echo "== Automatic security updates"
apt-get install -y -q unattended-upgrades git ufw
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' \
  >/etc/apt/apt.conf.d/20auto-upgrades
systemctl enable --now unattended-upgrades

echo "== Firewall: only SSH (22) is open; the site arrives through the Cloudflare Tunnel"
ufw allow OpenSSH >/dev/null
ufw --force enable >/dev/null
ufw status | head -n 5

mkdir -p /var/backups/sharelo /var/log/sharelo /var/lib/sharelo /etc/sharelo
chmod 700 /var/backups/sharelo /etc/sharelo

if [ ! -d "$SHARELO_DIR/.git" ]; then
  echo "== Cloning $SHARELO_REPO into $SHARELO_DIR"
  git clone -q --branch "$DEPLOY_BRANCH" "$SHARELO_REPO" "$SHARELO_DIR"
fi

echo "== Auto-deploy timer (every 10 minutes; AUTODEPLOY=0 in .env turns it off)"
install -m 0644 "$SHARELO_DIR/deploy/systemd/sharelo-autodeploy.service" /etc/systemd/system/
install -m 0644 "$SHARELO_DIR/deploy/systemd/sharelo-autodeploy.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now sharelo-autodeploy.timer

if [ ! -f "$SHARELO_DIR/.env" ]; then
  install -m 0600 "$SHARELO_DIR/deploy/env.server.example" "$SHARELO_DIR/.env"
  echo
  echo "STOP: fill in $SHARELO_DIR/.env (SECRET_KEY, SHARELO_HOST, TUNNEL_TOKEN), then run:"
  echo "  sudo $SHARELO_DIR/deploy/update.sh"
  exit 0
fi
echo
echo "Server ready. First start or manual update:  sudo $SHARELO_DIR/deploy/update.sh"
