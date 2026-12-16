#!/usr/bin/env sh
# TYMM tek komutla kurulum (Linux/macOS): sh kur.sh
set -eu
cd "$(dirname "$0")"
command -v docker >/dev/null || { echo "HATA: Docker kurulu degil."; exit 1; }
if [ ! -f .env ]; then
  printf 'POSTGRES_PASSWORD=%s\nTYMM_PUBLIC_URL=http://localhost:8000\n' "$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')" > .env
fi
docker compose up -d --build
for i in $(seq 1 60); do
  curl -fs http://localhost:8000/healthz >/dev/null 2>&1 && break; sleep 3
done
echo "HAZIR: http://localhost:8000/app/"
docker compose logs app | grep -iE "ilk kurulum|davet|edit" || true
