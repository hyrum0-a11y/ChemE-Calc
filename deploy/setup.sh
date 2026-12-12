#!/bin/sh
# One-time setup of ChemE-Calc on the Linode. Run as root on the server, after
# the deploy PR is merged:
#   git clone https://github.com/hyrum0-a11y/cheme-calc /root/cheme-calc; sh /root/cheme-calc/deploy/setup.sh
# Safe to run again: each step checks whether it is already done.
# It touches nothing of the other sites except adding one block to the Caddyfile
# (backed up first, validated, and restored if validation fails).
set -eu
DIR=/root/cheme-calc
PORT=8200
CADDYFILE=/etc/caddy/Caddyfile
SITE=cheme.hyrumjones.com

say() { printf '\n== %s\n' "$*"; }

say "Code"
if [ -d "$DIR/.git" ]; then
  echo "already cloned at $DIR"
else
  git clone https://github.com/hyrum0-a11y/cheme-calc "$DIR"
fi
cd "$DIR"

say ".env"
[ -f .env ] || cp .env.example .env
chmod 600 .env
echo "ok (mode 600, git-ignored)"

say "Port $PORT"
if ss -ltn "sport = :$PORT" | grep -q LISTEN && ! docker compose ps -q web | grep -q .; then
  echo "port $PORT is used by something else; stopping so nothing is disturbed" >&2
  exit 1
fi
echo "free"

say "Start the app"
docker compose up -d --build
for i in $(seq 1 30); do
  curl -fs "http://localhost:$PORT/api/health" >/dev/null && break
  sleep 1
done
curl -fs "http://localhost:$PORT/api/health" && echo

say "Caddy"
if grep -q "^$SITE" "$CADDYFILE"; then
  echo "$SITE already in $CADDYFILE"
else
  bak="$CADDYFILE.bak-$(date +%F-%H%M%S)"
  cp "$CADDYFILE" "$bak"
  printf '\n%s {\n\treverse_proxy 127.0.0.1:%s\n}\n' "$SITE" "$PORT" >> "$CADDYFILE"
  if caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1; then
    systemctl reload caddy
    echo "added $SITE (backup: $bak)"
  else
    cp "$bak" "$CADDYFILE"
    echo "caddy validate failed; Caddyfile restored from $bak" >&2
    exit 1
  fi
fi

say "Auto-deploy timer"
install -m 755 deploy/cheme-autodeploy /usr/local/sbin/cheme-autodeploy
install -m 644 deploy/cheme-autodeploy.service deploy/cheme-autodeploy.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now cheme-autodeploy.timer
systemctl list-timers cheme-autodeploy.timer --no-pager

say "Check every site (HTTPS for cheme can take a minute the first time)"
sleep 10
for d in cheme uslaw research homeschool-tracker authortools links; do
  printf "%s " $d
  curl -s -o /dev/null -w "%{http_code}\n" "https://$d.hyrumjones.com/" || echo failed
done
echo "Expect: cheme 200, uslaw 200, research 302, homeschool-tracker 302, authortools 200, links 401"
