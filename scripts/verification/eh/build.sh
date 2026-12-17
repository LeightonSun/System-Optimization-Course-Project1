#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
dest=${1:?supply a fixture directory}
mkdir -p "$dest"
for family in gcc clang; do
  cc=g++-13
  if [[ $family == clang ]]; then cc=clang++-18; fi
  "$cc" -std=c++17 -O2 -fcf-protection=branch -fPIE -pie -fno-lto -fuse-ld=lld \
    -Wl,--emit-relocs,--no-relax "$here/main.cc" "$here/leaf.cc" -o "$dest/$family-eh"
done
