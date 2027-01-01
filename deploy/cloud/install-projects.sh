#!/bin/bash
# Provision only a new, dedicated image. Never format an existing file or device.
set -euo pipefail
cd "$(dirname "$0")"
root=/var/lib/bud-next-computer
image="$root/projects.img"
test -d "$root"
if [[ ! -e "$image" ]]; then
  tmp=$(mktemp "$root/.projects.XXXXXXXX")
  trap 'rm -f "$tmp"' EXIT
  fallocate -l 2G "$tmp"
  mkfs.ext4 -q -m 0 -E nodiscard "$tmp"
  ln -T "$tmp" "$image"
fi
install -m 644 var-lib-budprojects.mount bud-cloud-apps.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now var-lib-budprojects.mount
mountpoint -q /var/lib/budprojects
chmod 700 /var/lib/budprojects
systemctl enable --now bud-cloud-apps.service
