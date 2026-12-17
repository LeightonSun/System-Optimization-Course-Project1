#!/usr/bin/env bash
# Linux launcher, including hosts with only Docker installed.
set -euo pipefail
if (( $# == 0 )); then set -- run; fi
base=$(cd "$(dirname "$0")" && pwd)
BOLT_EXPECTED_REV=$(<"$base/llvm-revision.txt")
[[ "$BOLT_EXPECTED_REV" =~ ^[0-9a-f]{40}$ ]] || { echo 'Expected a full LLVM commit.' >&2; exit 1; }
image=bolt-course/hot-leaves:eee0abf5
archive="$base/build/bolt-hot-leaves-linux-amd64.tar.gz"
# Docker Desktop can expose the Windows CLI without a native WSL socket.
# Keep Linux paths for native clients. Only the Windows CLI needs wslpath.
client=docker
linux_engine() {
  local engine
  engine=$("$1" info --format '{{.OSType}}' 2>/dev/null) || return 1
  [[ ${engine%$'\r'} == linux ]]
}
if ! linux_engine "$client"; then
  if [[ -n ${WSL_DISTRO_NAME:-} ]] && command -v wslpath >/dev/null &&
      command -v docker.exe >/dev/null && linux_engine docker.exe; then
    client=docker.exe
  else
    echo "Start a Linux Docker engine before running this script." >&2
    exit 1
  fi
fi
host_path() {
  if [[ $client == docker.exe ]]; then wslpath -w "$1"; else printf '%s\n' "$1"; fi
}
if ! "$client" image inspect "$image" >/dev/null 2>&1; then
  [[ -f "$archive" ]] || { printf 'Place the course archive at %s\n' "$archive" >&2; exit 1; }
  "$client" load -i "$(host_path "$archive")"
fi
mkdir -p "$base/results"
user="$(id -u):$(id -g)"
# Use the image UID for a Windows drive shared with test.cmd. Native
# Linux mounts (including the WSL home directory) retain the host UID.
if [[ -n ${WSL_DISTRO_NAME:-} && $base =~ ^/mnt/[a-zA-Z]/ ]] &&
   [[ $client == docker.exe || $("$client" info --format '{{.OperatingSystem}}') == *"Docker Desktop"* ]]; then
  reports="$base/results"
  user=65534:65534
elif [[ $(id -u) == 0 ]]; then
  # Do not run the payload as root on a Linux host.
  reports="$base/results/root-runs"
  if [[ ! -e $reports ]]; then
    mkdir "$reports"
    chown 65534:65534 "$reports"
  fi
  [[ -d $reports && ! -L $reports ]] || exit 1
  user=65534:65534
else
  reports="$base/results"
fi
echo "Saving reports under $reports"
mount_source=$(host_path "$reports")
# The Windows Docker client can run via WSL interop without inheriting Linux variables.
exec "$client" run --env "BOLT_EXPECTED_REV=$BOLT_EXPECTED_REV" --pull=never --rm --network none --cap-drop ALL \
  --security-opt no-new-privileges --user "$user" \
  --mount "type=bind,source=$mount_source,target=/reports" "$image" --export /reports "$@"
