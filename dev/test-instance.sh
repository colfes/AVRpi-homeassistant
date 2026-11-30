#!/usr/bin/env bash
# Manage the local Home Assistant test instance (see docker-compose.yml).
#
#   dev/test-instance.sh up     start, onboard with a random password
#                               (saved to dev/.credentials, mode 600)
#   dev/test-instance.sh panel  send a command to the simulated receiver,
#                               e.g. "150VL" (volume) or "PF" (standby)
#   dev/test-instance.sh down   stop and delete everything
set -euo pipefail
cd "$(dirname "$0")"
URL=http://127.0.0.1:8123
CLIENT_ID="$URL/"

case "${1:-}" in
up)
  mkdir -p ha-config
  docker compose up -d
  echo -n "Waiting for Home Assistant"
  until curl -sf "$URL/api/onboarding" >/dev/null; do echo -n .; sleep 2; done; echo
  if [ ! -f .credentials ]; then
    # Secrets reach curl through stdin (printf is a shell builtin), never as
    # command-line arguments, which other users of the machine could see in `ps`.
    password=$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-24)
    code=$(printf '{"client_id":"%s","name":"Tester","username":"tester","password":"%s","language":"en"}' \
        "$CLIENT_ID" "$password" |
      curl -sf -X POST "$URL/api/onboarding/users" -H 'Content-Type: application/json' --data @- |
      python3 -c 'import json,sys; print(json.load(sys.stdin)["auth_code"])')
    token=$(printf 'grant_type=authorization_code&code=%s&client_id=%s' "$code" "$CLIENT_ID" |
      curl -sf -X POST "$URL/auth/token" --data @- |
      python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
    post_authed() {  # $1 = API path, $2 = JSON body (no secrets in it)
      printf 'header = "Authorization: Bearer %s"\n' "$token" |
        curl -sf -K - -X POST "$URL$1" -H 'Content-Type: application/json' -d "$2" >/dev/null
    }
    post_authed /api/onboarding/core_config '{}'
    post_authed /api/onboarding/analytics '{}'
    post_authed /api/onboarding/integration \
      "{\"client_id\":\"$CLIENT_ID\",\"redirect_uri\":\"$URL/?auth_callback=1\"}"
    (umask 077; printf 'HA_URL=%s\nHA_USER=tester\nHA_PASSWORD=%s\n' "$URL" "$password" > .credentials)
  fi
  echo "Home Assistant is up at $URL (login in dev/.credentials)."
  echo "Add the integration with host 'receiver' (the simulator)."
  ;;
panel)
  printf '%s\r' "${2:?command, e.g. 150VL}" | timeout 2 nc 127.0.0.1 2323 || true
  ;;
down)
  docker compose down -v
  # ha-config is owned by root (written by the container): delete it from one.
  docker run --rm -v "$PWD:/dev-dir" python:3.14-slim rm -rf /dev-dir/ha-config /dev-dir/screenshots
  rm -f .credentials
  ;;
*)
  sed -n '2,10p' "$0"; exit 1 ;;
esac
