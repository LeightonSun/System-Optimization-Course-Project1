#!/usr/bin/env bash
# Create an offline BuildKit context using a clean staging area.
set -euo pipefail
export LC_ALL=C
repo=$(cd "$(dirname "$0")/.." && pwd)
asset=$(realpath "${1:?usage: bash docker/prepare.sh MATERIALS TOOLROOT EMPTY_CONTEXT}")
tools=$(realpath "${2:?missing BOLT toolroot}")
out=${3:?missing build directory}
mkdir -p "$out"
[[ -z $(ls -A "$out") ]] || { echo "Use an empty build directory." >&2; exit 1; }
out=$(realpath "$out")
cd "$repo"
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
p="$root/opt"
mkdir -p "$p/tools/fixtures" "$out/course" "$out/packages"
cp "$asset/base/ubuntu-base-24.04.5-base-amd64.tar.gz" "$out/"
cp "$asset/base/packages/"*.deb "$out/packages/"
cp docker/Dockerfile "$out/"
rev=$(<llvm-revision.txt)
[[ "$rev" =~ ^[0-9a-f]{40}$ ]]
for variant in official build; do
  "$tools/$variant/bin/llvm-bolt" --version | grep -Fx "BOLT revision $rev"
  install -Dm755 "$tools/$variant/bin/llvm-bolt" "$p/tools/$variant/bin/llvm-bolt"
  install -Dm644 "$tools/$variant/lib/libbolt_rt_instr.a" "$p/tools/$variant/lib/libbolt_rt_instr.a"
done
bash scripts/verification/eh/build.sh "$p/tools/fixtures"
clang-18 -std=c11 -Wall -Wextra -Werror -O2 scripts/benchmark/time-one.c -o "$p/tools/fixtures/time-one"
PYTHONPATH=. python3 -B docker/collect.py "$asset" "$p"
if find "$p" \( -type l -o -name .git \) -print -quit | grep -q .; then
  echo "Unexpected symbolic link or repository in staging." >&2
  exit 1
fi
chmod -R a+rX "$p"
tar --sort=name --numeric-owner --owner=0 --group=0 -cf "$out/payload.tar" -C "$root" opt
cp -R test.sh test-docker.sh test.cmd llvm-revision.txt README.md scripts patches docker "$out/course/"
printf 'Context: %s\n' "$out"
