#!/usr/bin/env bash
set -Eeuo pipefail

REPOSITORY="${AMBER_GITHUB_REPOSITORY:-Autumn-one/amber}"
RELEASE_TAG="${AMBER_TELEMETRY_RELEASE_TAG:-telemetry-latest}"
PORT="${AMBER_TELEMETRY_PORT:-8787}"
PUBLIC_HOST="${AMBER_TELEMETRY_HOST:-}"
LOCAL_ONLY=0
OPEN_FIREWALL=1

usage() {
  cat <<'EOF'
Usage: install.sh [--repository owner/repo] [--port 8787] [--host public-ip]
                  [--local-only] [--no-firewall]
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repository) REPOSITORY="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --host) PUBLIC_HOST="$2"; shift 2 ;;
    --local-only) LOCAL_ONLY=1; shift ;;
    --no-firewall) OPEN_FIREWALL=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run this installer through sudo." >&2
  exit 1
fi
if ! [[ "$PORT" =~ ^[0-9]+$ ]] || (( PORT < 1 || PORT > 65535 )); then
  echo "Invalid port: $PORT" >&2
  exit 1
fi
for command in curl sha256sum systemctl install awk od tr sed head seq sleep hostname grep; do
  command -v "$command" >/dev/null 2>&1 || { echo "Missing command: $command" >&2; exit 1; }
done

case "$(uname -m)" in
  x86_64|amd64) ARCH="amd64" ;;
  aarch64|arm64) ARCH="arm64" ;;
  *) echo "Unsupported architecture: $(uname -m)" >&2; exit 1 ;;
esac

ASSET="amber-telemetry-linux-${ARCH}"
RELEASE_ROOT="https://github.com/${REPOSITORY}/releases/download/${RELEASE_TAG}"
TEMP_DIRECTORY="$(mktemp -d)"
trap 'rm -rf "$TEMP_DIRECTORY"' EXIT

echo "Downloading Amber telemetry for linux/${ARCH}..."
curl -fL --retry 3 --proto '=https' --tlsv1.2 \
  "${RELEASE_ROOT}/${ASSET}" -o "${TEMP_DIRECTORY}/${ASSET}"
curl -fL --retry 3 --proto '=https' --tlsv1.2 \
  "${RELEASE_ROOT}/${ASSET}.sha256" -o "${TEMP_DIRECTORY}/${ASSET}.sha256"
(cd "$TEMP_DIRECTORY" && sha256sum -c "${ASSET}.sha256")

install -m 0755 "${TEMP_DIRECTORY}/${ASSET}" /usr/local/bin/amber-telemetry

ADMIN_TOKEN=""
INGEST_TOKEN=""
if [[ -f /etc/amber-telemetry.env ]]; then
  ADMIN_TOKEN="$(sed -n 's/^AMBER_TELEMETRY_ADMIN_TOKEN=//p' /etc/amber-telemetry.env | head -n 1)"
  INGEST_TOKEN="$(sed -n 's/^AMBER_TELEMETRY_INGEST_TOKEN=//p' /etc/amber-telemetry.env | head -n 1)"
fi
generate_token() {
  od -An -N32 -tx1 /dev/urandom | tr -d ' \n'
}
if [[ -z "$ADMIN_TOKEN" ]]; then ADMIN_TOKEN="$(generate_token)"; fi
while [[ -z "$INGEST_TOKEN" || "$INGEST_TOKEN" == "$ADMIN_TOKEN" ]]; do
  INGEST_TOKEN="$(generate_token)"
done

if (( LOCAL_ONLY )); then
  LISTEN_ADDRESS="127.0.0.1:${PORT}"
  TLS_CERT=""
  TLS_KEY=""
else
  LISTEN_ADDRESS="0.0.0.0:${PORT}"
  TLS_CERT="/var/lib/amber-telemetry/server.crt"
  TLS_KEY="/var/lib/amber-telemetry/server.key"
fi

cat >/etc/amber-telemetry.env <<EOF
AMBER_TELEMETRY_LISTEN=${LISTEN_ADDRESS}
AMBER_TELEMETRY_DATABASE=/var/lib/amber-telemetry/telemetry.db
AMBER_TELEMETRY_LEGACY_JSONL=/var/lib/amber-telemetry/sessions.jsonl
AMBER_TELEMETRY_STALE_AFTER=90s
AMBER_TELEMETRY_ADMIN_TOKEN=${ADMIN_TOKEN}
AMBER_TELEMETRY_INGEST_TOKEN=${INGEST_TOKEN}
AMBER_TELEMETRY_TLS_CERT=${TLS_CERT}
AMBER_TELEMETRY_TLS_KEY=${TLS_KEY}
EOF
chmod 0600 /etc/amber-telemetry.env

cat >/etc/systemd/system/amber-telemetry.service <<'EOF'
[Unit]
Description=Amber telemetry collector
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
DynamicUser=yes
StateDirectory=amber-telemetry
StateDirectoryMode=0750
EnvironmentFile=/etc/amber-telemetry.env
ExecStart=/usr/local/bin/amber-telemetry serve
Restart=on-failure
RestartSec=2
UMask=0077
NoNewPrivileges=yes
PrivateDevices=yes
PrivateTmp=yes
ProtectHome=yes
ProtectKernelModules=yes
ProtectKernelTunables=yes
ProtectSystem=strict
RestrictSUIDSGID=yes

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable amber-telemetry.service >/dev/null
systemctl restart amber-telemetry.service

if (( LOCAL_ONLY )); then
  HEALTH_URL="http://127.0.0.1:${PORT}/healthz"
else
  HEALTH_URL="https://127.0.0.1:${PORT}/healthz"
fi
for _ in $(seq 1 30); do
  if curl -fkSs --max-time 2 "$HEALTH_URL" >/dev/null; then break; fi
  sleep 1
done
curl -fkSs --max-time 3 "$HEALTH_URL" >/dev/null || {
  systemctl status amber-telemetry.service --no-pager >&2
  exit 1
}

if (( ! LOCAL_ONLY && OPEN_FIREWALL )); then
  if command -v ufw >/dev/null 2>&1 && ufw status | grep -q '^Status: active'; then
    ufw allow "${PORT}/tcp" >/dev/null
  elif command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
    firewall-cmd --permanent --add-port="${PORT}/tcp" >/dev/null
    firewall-cmd --reload >/dev/null
  fi
fi

if [[ -z "$PUBLIC_HOST" ]]; then
  PUBLIC_HOST="$(hostname -I 2>/dev/null | awk '{print $1}')"
fi
if [[ -z "$PUBLIC_HOST" ]]; then PUBLIC_HOST="SERVER_IP"; fi

FINGERPRINT=""
SCHEME="http"
if (( ! LOCAL_ONLY )); then
  FINGERPRINT="$(/usr/local/bin/amber-telemetry fingerprint --cert "$TLS_CERT")"
  SCHEME="https"
fi
ADMIN_URL="${SCHEME}://${PUBLIC_HOST}:${PORT}/admin/"

cat >/root/amber-telemetry-credentials.txt <<EOF
Admin URL: ${ADMIN_URL}
Admin token: ${ADMIN_TOKEN}
Ingest token: ${INGEST_TOKEN}
Certificate SHA-256: ${FINGERPRINT}
EOF
chmod 0600 /root/amber-telemetry-credentials.txt

echo
echo "Amber telemetry is ready."
echo "Admin URL: ${ADMIN_URL}"
echo "Admin token: ${ADMIN_TOKEN}"
echo "Ingest token: ${INGEST_TOKEN}"
if [[ -n "$FINGERPRINT" ]]; then
  echo "Certificate SHA-256: ${FINGERPRINT}"
fi
echo "Credentials backup: /root/amber-telemetry-credentials.txt"
echo
echo "Install automatic Windows sync with:"
echo "  irm https://github.com/${REPOSITORY}/releases/download/${RELEASE_TAG}/amber-telemetry-install-windows-sync.ps1 | iex"
