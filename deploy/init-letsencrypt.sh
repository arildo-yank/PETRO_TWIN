#!/usr/bin/env bash
# One-time TLS bootstrap for the PETRO TWIN stack.
# Solves the chicken-and-egg problem: nginx needs a cert to start, certbot
# needs nginx running to answer the ACME challenge. We drop a dummy cert,
# start nginx, obtain the real cert over HTTP-01, then reload nginx.
#
# Run once from the repo root on the VPS:  ./deploy/init-letsencrypt.sh
set -euo pipefail

cd "$(dirname "$0")/.."   # repo root

# --- load DOMAIN / EMAIL / STAGING from .env ---
[ -f .env ] || { echo "ERROR: .env not found (copy .env.example → .env first)"; exit 1; }
set -a; . ./.env; set +a

: "${DOMAIN:?Set DOMAIN in .env}"
EMAIL="${EMAIL:-}"
STAGING="${STAGING:-0}"     # set STAGING=1 while testing to avoid rate limits

data_path="./deploy/certbot"

# Prefer the Compose v2 plugin (`docker compose`); fall back to standalone.
if docker compose version >/dev/null 2>&1; then
  compose() { docker compose "$@"; }
elif command -v docker-compose >/dev/null 2>&1; then
  compose() { docker-compose "$@"; }
else
  echo "ERROR: neither 'docker compose' nor 'docker-compose' is available"; exit 1
fi

if [ -d "$data_path/conf/live/$DOMAIN" ]; then
  read -rp "Existing certificate for $DOMAIN found. Replace it? (y/N) " ok
  [[ "$ok" =~ ^[Yy]$ ]] || exit 0
fi

echo "### Downloading recommended TLS parameters ..."
mkdir -p "$data_path/conf" "$data_path/www"
if [ ! -e "$data_path/conf/options-ssl-nginx.conf" ] || [ ! -e "$data_path/conf/ssl-dhparams.pem" ]; then
  curl -sSf https://raw.githubusercontent.com/certbot/certbot/main/certbot-nginx/src/certbot_nginx/_internal/tls_configs/options-ssl-nginx.conf \
    > "$data_path/conf/options-ssl-nginx.conf"
  curl -sSf https://raw.githubusercontent.com/certbot/certbot/main/certbot/certbot/ssl-dhparams.pem \
    > "$data_path/conf/ssl-dhparams.pem"
fi

echo "### Creating a dummy certificate for $DOMAIN ..."
live_path="/etc/letsencrypt/live/$DOMAIN"
mkdir -p "$data_path/conf/live/$DOMAIN"
compose run --rm --entrypoint "\
  openssl req -x509 -nodes -newkey rsa:2048 -days 1 \
    -keyout '$live_path/privkey.pem' \
    -out '$live_path/fullchain.pem' \
    -subj '/CN=localhost'" certbot

echo "### Building images and starting nginx ..."
compose build
compose up --force-recreate -d web

echo "### Removing the dummy certificate ..."
compose run --rm --entrypoint "\
  rm -Rf /etc/letsencrypt/live/$DOMAIN \
    && rm -Rf /etc/letsencrypt/archive/$DOMAIN \
    && rm -Rf /etc/letsencrypt/renewal/$DOMAIN.conf" certbot

echo "### Requesting the real Let's Encrypt certificate for $DOMAIN ..."
email_arg="--register-unsafely-without-email"
[ -n "$EMAIL" ] && email_arg="--email $EMAIL"
staging_arg=""; [ "$STAGING" != "0" ] && staging_arg="--staging"

compose run --rm --entrypoint "\
  certbot certonly --webroot -w /var/www/certbot \
    $staging_arg $email_arg \
    -d $DOMAIN \
    --rsa-key-size 4096 --agree-tos --non-interactive --force-renewal" certbot

echo "### Reloading nginx ..."
compose exec web nginx -s reload

echo
echo "### Done. Bringing the full stack up ..."
compose up -d
echo "Visit: https://$DOMAIN"
