#!/usr/bin/env bash
# Optional rebuild of the source packages on Ubuntu 24.04.
# Do this outside a benchmark run. Never overwrite the frozen binaries.
set -euo pipefail
export LC_ALL=C TZ=UTC
base=$(cd "$(dirname "$0")" && pwd)
archive=$(cd "${1:?supply /opt/sources/packages copied out of the image}" && pwd)
out=${2:?supply a new output directory on a Linux filesystem}
mkdir -p "$out"
[[ -z $(ls -A "$out") ]] || { echo "Use an empty directory." >&2; exit 1; }
out=$(cd "$out" && pwd)
jobs=${JOBS:-3}
[[ "$jobs" =~ ^[1-9][0-9]*$ ]]
for tool in cmake ninja make clang-18 clang++-18 gcc-13 g++-13 ld.lld m4 bison flex readelf; do
  command -v "$tool" >/dev/null
done
mkdir -p "$out"/{logs,build,orig,bin/gcc,bin/clang}
while IFS=/ read -r _ package file; do
  [[ -n $file && -f $archive/$file ]]
  mkdir -p "$out/orig/$package"
  tar -xf "$archive/$file" --strip-components=1 -C "$out/orig/$package"
done < "$base/sources.txt"
cp -a "$archive/01-qbsort" "$out/orig/qbsort"

configure_cmake() {
  cmake -S "$src" -B . -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_FLAGS_RELEASE="$CFLAGS" -DCMAKE_CXX_FLAGS_RELEASE="$CXXFLAGS" \
    -DBUILD_SHARED_LIBS=OFF -DCMAKE_EXE_LINKER_FLAGS="$LDFLAGS" "$@"
}
configure_make() {
  cp -a "$src"/. .
  ./configure --prefix="$obj/prefix" --disable-nls "$@"
}
keep_binary() {
  local name=${2:-$app}
  readelf -SW "$1" | grep -F '.rela.text ' >/dev/null
  readelf -SW "$1" | grep -F '.symtab ' >/dev/null
  install -m755 "$1" "$out/bin/$cc/$name"
}

build_program() (
  local cc=$1 app=$2
  local src="$out/orig/$app" obj="$out/build/$cc-$app"
  export CC=gcc-13 CXX=g++-13 CFLAGS="-O3 -DNDEBUG -fPIE -fno-reorder-blocks-and-partition"
  if [[ $cc == clang ]]; then
    export CC=clang-18 CXX=clang++-18 CFLAGS="-O3 -DNDEBUG -fPIE"
  fi
  export CXXFLAGS="$CFLAGS" LDFLAGS="-fuse-ld=lld -pie -Wl,--emit-relocs,--no-relax,--build-id"
  # Flags here are fixed strings, not command text supplied by a caller.
  read -r -a cflags <<< "$CFLAGS"
  read -r -a ldflags <<< "$LDFLAGS"
  mkdir -p "$obj"
  cd "$obj"
  set -x
  case "$app" in
    cmark)
      configure_cmake -DCMARK_SHARED=OFF -DCMARK_TESTS=OFF
      ninja -j "$jobs"
      keep_binary src/cmark ;;
    libxml2)
      configure_cmake -DLIBXML2_WITH_TESTS=OFF -DLIBXML2_WITH_PYTHON=OFF \
        -DLIBXML2_WITH_ZLIB=OFF -DLIBXML2_WITH_LZMA=OFF
      ninja -j "$jobs" xmllint
      keep_binary xmllint ;;
    libxslt)
      ninja -j "$jobs" -C "$out/build/$cc-libxml2"
      cmake --install "$out/build/$cc-libxml2" --prefix "$obj/deps"
      configure_cmake -DCMAKE_PREFIX_PATH="$obj/deps" -DLIBXSLT_WITH_PYTHON=OFF -DLIBXSLT_WITH_TESTS=OFF
      ninja -j "$jobs" xsltproc
      keep_binary "$(find . -type f -name xsltproc -print -quit)" ;;
    jansson)
      configure_cmake -DJANSSON_BUILD_DOCS=OFF
      ninja -j "$jobs"
      keep_binary "$(find . -type f -name json_process -print -quit)" ;;
    yajl)
      configure_cmake
      ninja -j "$jobs"
      keep_binary "$(find . -type f -name json_reformat -print -quit)" ;;
    json-c)
      configure_cmake -DBUILD_STATIC_LIBS=ON -DBUILD_TESTING=OFF -DDISABLE_WERROR=ON -DBUILD_APPS=ON
      ninja -j "$jobs" json_parse
      keep_binary apps/json_parse ;;
    brotli)
      configure_cmake -DBROTLI_DISABLE_TESTS=ON
      ninja -j "$jobs" brotli
      keep_binary brotli ;;
    lz4)
      cp -a "$src"/. .
      make -C programs -j "$jobs" lz4 CC="$CC" CFLAGS="$CFLAGS" LDFLAGS="$LDFLAGS"
      keep_binary programs/lz4 ;;
    gawk)
      # The frozen build auto-detected no MPFR headers. Force the same
      # configuration even on hosts with the development package installed.
      configure_make --disable-extensions --disable-mpfr --without-readline
      make -C support -j "$jobs"
      make -j "$jobs" gawk
      keep_binary gawk ;;
    mawk|gzip)
      configure_make
      make -j "$jobs"
      keep_binary "$app" ;;
    sed)
      configure_make --without-selinux
      make -j "$jobs"
      keep_binary sed/sed ;;
    grep)
      configure_make --disable-perl-regexp
      make -j "$jobs"
      keep_binary src/grep ;;
    bash)
      configure_make --without-bash-malloc --disable-readline
      make -j "$jobs"
      keep_binary bash ;;
    bc)
      cp -a "$src"/. .
      ./configure --without-readline --without-libedit --disable-nls --prefix="$obj/root"
      make -j "$jobs" -C lib
      make -j "$jobs" -C dc
      make -j "$jobs" -C bc
      keep_binary dc/dc dc
      keep_binary bc/bc gnu-bc ;;
    mujs)
      cd "$src"
      "$CC" "${cflags[@]}" -std=gnu99 main.c one.c "${ldflags[@]}" -lm -o "$obj/mujs"
      keep_binary "$obj/mujs" ;;
    quickjs)
      cp -a "$src"/. .
      make -j "$jobs" CC="$CC" CONFIG_LTO= CONFIG_WERROR= \
        CFLAGS_OPT="$CFLAGS -fwrapv -D_GNU_SOURCE -DCONFIG_VERSION=\\\"$(cat VERSION)\\\"" \
        LDFLAGS="$LDFLAGS" qjs
      keep_binary qjs ;;
    duktape)
      cd "$src"
      "$CC" "${cflags[@]}" -std=gnu99 -Isrc -DDUK_CMDLINE_PRINTALERT_SUPPORT \
        -Iextras/print-alert extras/print-alert/duk_print_alert.c src/duktape.c \
        examples/cmdline/duk_cmdline.c "${ldflags[@]}" -lm -o "$obj/duk"
      keep_binary "$obj/duk" ;;
    flac)
      configure_cmake -DINSTALL_MANPAGES=OFF -DBUILD_PROGRAMS=ON -DBUILD_EXAMPLES=OFF \
        -DBUILD_TESTING=OFF -DBUILD_DOCS=OFF -DWITH_OGG=OFF
      ninja -j "$jobs" flacapp
      keep_binary "$(find . -type f -name flac -print -quit)" ;;
    lame)
      cp -a "$src"/. .
      ./configure --prefix="$obj/prefix" --disable-shared --disable-decoder
      make -j "$jobs" -C libmp3lame
      make -j "$jobs" -C frontend
      keep_binary frontend/lame ;;
    graphviz)
      configure_cmake -DENABLE_PYTHON=OFF -DENABLE_SWIG=OFF -DWITH_EXPAT=OFF -DBUILD_TESTING=OFF
      ninja -j "$jobs" dot
      keep_binary "$(find . -type f -name dot -print -quit)" ;;
    libjpeg-turbo)
      configure_cmake -DWITH_SIMD=OFF -DENABLE_SHARED=OFF -DENABLE_STATIC=ON
      ninja -j "$jobs" jpeg-static ;;
    qpdf)
      local jpeg_src="$out/orig/libjpeg-turbo/src" jpeg="$out/build/$cc-libjpeg-turbo"
      mkdir -p "$obj/deps"/{lib,include}
      cp "$jpeg/libjpeg.a" "$obj/deps/lib/"
      cp "$jpeg_src"/{jerror.h,jmorecfg.h,jpeglib.h} "$jpeg/jconfig.h" "$obj/deps/include/"
      configure_cmake -DCMAKE_PREFIX_PATH="$obj/deps" -DBUILD_STATIC_LIBS=ON -DBUILD_DOC=OFF \
        -DUSE_IMPLICIT_CRYPTO=OFF -DREQUIRE_CRYPTO_NATIVE=ON -DBUILD_TESTING=OFF
      ninja -j "$jobs" qpdf
      keep_binary "$(find . -type f -name qpdf -print -quit)" ;;
    qbsort)
      cd "$src"
      "$CC" "${cflags[@]}" "${ldflags[@]}" -std=gnu17 -Wno-implicit-int \
        -Wno-implicit-function-declaration -Wno-incompatible-pointer-types -Wno-int-conversion \
        benchmark.c readlist.c sort.c -lm -o "$obj/qbsort"
      keep_binary "$obj/qbsort" ;;
    *) exit 1 ;;
  esac
)

# libxml2 and libjpeg-turbo must precede their consumers.
for cc in gcc clang; do
  for app in gawk grep sed json-c cmark bc mawk jansson yajl libxml2 brotli gzip \
             lz4 mujs quickjs duktape bash flac lame qbsort libjpeg-turbo qpdf libxslt graphviz; do
    echo "Building $cc/$app"
    build_program "$cc" "$app" > "$out/logs/$cc-$app.log" 2>&1
  done
done
test "$(find "$out/bin" -type f | wc -l)" = 48
printf 'Finished. The new executables are in %s/bin.\n' "$out"
