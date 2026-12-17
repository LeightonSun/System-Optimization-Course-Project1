#!/usr/bin/env bash
# Additional configuration check, independent of the timed matrix.
set -euo pipefail
export LC_ALL=C TZ=UTC
archive=$(realpath "${1:?path to gawk_5.3.2.orig.tar.xz}")
out=${2:?empty destination directory}
mkdir -p "$out"
[[ -f $archive && -z $(ls -A "$out") ]] || exit 1
out=$(cd "$out" && pwd)
for cc in gcc clang;do
  mkdir -p "$out/$cc" "$out/build-$cc"
  tar -xf "$archive" --strip-components=1 -C "$out/build-$cc"
  (
    cd "$out/build-$cc"
    export CC=gcc-13 CFLAGS="-O3 -DNDEBUG -fPIE -fno-reorder-blocks-and-partition"
    if [[ $cc == clang ]];then export CC=clang-18 CFLAGS="-O3 -DNDEBUG -fPIE";fi
    export LDFLAGS="-fuse-ld=lld -pie -Wl,--emit-relocs,--no-relax,--build-id ${LDFLAGS:-}"
    ./configure --prefix="$out/build-$cc/prefix" --disable-nls --disable-extensions \
      --enable-mpfr --without-readline
    grep -F '#define HAVE_MPFR 1' config.h
    make -C support -j "${JOBS:-3}"
    make -j "${JOBS:-3}" gawk
    readelf -d gawk | grep -F 'libmpfr.so'
    readelf -SW gawk | grep -F '.rela.text '
    install -m755 gawk "$out/$cc/gawk"
  ) >"$out/$cc.log" 2>&1
  "$out/$cc/gawk" --version | sed -n '1p'
done
