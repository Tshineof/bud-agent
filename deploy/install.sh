#!/bin/bash
set -euo pipefail

root=/opt/bud-next
release=$(cd "$(dirname "$0")/.." && pwd -P)
[[ $release =~ ^/opt/bud-next/releases/[0-9a-f]{40}$ ]]
exec 9>"$root/install.lock"
flock -n 9 || { echo "Another deployment is running" >&2; exit 1; }

envfile=/etc/bud-next/service.env
[[ $(stat -c '%u:%g:%a' "$envfile") == 0:0:600 ]]
if ! id bud-next >/dev/null 2>&1; then
  useradd --system --user-group --home-dir /var/lib/bud-next --shell /usr/sbin/nologin bud-next
fi

cd "$release"
# An API-only release has no frontend assets yet.
if [[ -d web/dist && -n $(ls -A web/dist) ]]; then
  test -s web/dist/index.html
else
  install -d -m 755 web/dist
fi
python=/opt/bud-python/cpython-3.12.13-linux-x86_64-gnu/bin/python3.12
/usr/local/bin/uv sync --frozen --no-dev --no-python-downloads --python "$python"

# Validate the actual systemd environment before replacing a working release.
port=$(systemd-run --quiet --wait --pipe --collect --uid=bud-next \
  --working-directory="$release" --property="EnvironmentFile=$envfile" \
  "$release/.venv/bin/python" -B -c '
from ipaddress import ip_address
from pathlib import Path
from bud.app.config import Config
config = Config.from_env()
if config.host != "localhost" and not ip_address(config.host).is_loopback:
    raise SystemExit("Expected loopback host")
if config.data_dir != Path("/var/lib/bud-next") or not config.port:
    raise SystemExit("Invalid data directory or port")
print(config.port)
')
pid=0
if systemctl is-active --quiet bud-next.service; then
  pid=$(systemctl show --property=MainPID --value bud-next.service)
fi
listeners=$(ss -Hlntp "sport = :$port")
if [[ -n $listeners ]] && grep -qv "pid=$pid," <<< "$listeners"; then
  echo "Port is in use" >&2
  exit 1
fi

if grep -qx 'BUD_COMPUTER=1' "$envfile"; then
  test -f "$release/computer/broker.py"
  docker build -t "bud-next-browser:${release##*/}" "$release/computer"
  docker tag "bud-next-browser:${release##*/}" bud-next-browser:current
  install -m 644 deploy/bud-next-computer.service /etc/systemd/system/
fi

ln -sfn "$release" "$root/current.new"
mv -Tf "$root/current.new" "$root/current"
install -m 644 deploy/bud-next.service /etc/systemd/system/
systemctl daemon-reload
if grep -qx 'BUD_COMPUTER=1' "$envfile"; then
  systemctl enable bud-next-computer.service
  systemctl restart bud-next-computer.service
  for i in {1..20}; do
    [[ -S /run/bud-next-computer/control.sock ]] && break
    sleep 1
  done
  test -S /run/bud-next-computer/control.sock
  systemctl is-active --quiet bud-next-computer.service
fi
systemctl enable bud-next.service
systemctl restart bud-next.service
for i in {1..20}; do
  if [[ $(curl --noproxy '*' -so /dev/null -w '%{http_code}' --max-time 2 \
      "http://localhost:$port/api/sessions/main/snapshot") == 401 ]]; then
    systemctl is-active bud-next.service
    readlink "$root/current"
    exit 0
  fi
  sleep 1
done
echo "bud-next failed its startup check" >&2
exit 1
