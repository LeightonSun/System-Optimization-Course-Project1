#!/usr/bin/env bash
# Extract a fixed main snapshot and build both tools with the same configuration.
set -euo pipefail
export LC_ALL=C PYTHONDONTWRITEBYTECODE=1
base=$(cd "$(dirname "$0")/../.." && pwd)
rev=$(<"$base/llvm-revision.txt")
[[ "$rev" =~ ^[0-9a-f]{40}$ ]] || { echo "Expected a fixed LLVM revision." >&2; exit 1; }
repo=${1:?usage: bash scripts/build/bolt.sh LLVM_GIT_DIR EMPTY_OUTPUT_DIR}
dest=${2:?specify a new or empty directory on the Linux file system}
jobs=${JOBS:-6}
tests=${RUN_LIT:-0}
[[ "$jobs" =~ ^[1-9][0-9]*$ && "$tests" =~ ^[01]$ ]]
patch="$base/patches/bolt-hot-leaves.patch"
[[ -s "$patch" && $(git -C "$repo" rev-parse "$rev^{commit}") == "$rev" ]]
mkdir -p "$dest"
dest=$(cd "$dest" && pwd)
if [[ -n "$(ls -A "$dest")" ]]; then echo "Use an empty output directory." >&2; exit 2; fi
mkdir -p "$dest"/{source,official/bin,official/lib,logs}
git -C "$repo" archive "$rev" bolt clang cmake libc libunwind lld llvm runtimes third-party |
  tar -x -C "$dest/source"
cd "$dest"
(cd source && git apply --check --whitespace=error-all "$patch")
common=(
  -G Ninja -DCMAKE_BUILD_TYPE=Release -DLLVM_TARGETS_TO_BUILD=X86
  -DLLVM_ENABLE_ZLIB=FORCE_ON -DLLVM_ENABLE_ZSTD=FORCE_ON -DLLVM_USE_LINKER=lld
  -DCMAKE_C_COMPILER=clang-18 -DCMAKE_CXX_COMPILER=clang++-18
  -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF
  -DLLVM_PARALLEL_LINK_JOBS=1 -DLLVM_FORCE_VC_REVISION="$rev"
  -DLLVM_FORCE_VC_REPOSITORY=https://github.com/llvm/llvm-project.git
)
clang=${CLANG_FOR_LIT:-}
if (( tests )); then
  python3 -c 'import psutil'
  if [[ -z "$clang" ]]; then
    cmake -S source/llvm -B compiler "${common[@]}" -DLLVM_ENABLE_ASSERTIONS=OFF \
      -DLLVM_INCLUDE_TESTS=OFF -DLLVM_ENABLE_PROJECTS=clang \
      -DCLANG_ENABLE_STATIC_ANALYZER=OFF -DCLANG_ENABLE_ARCMT=OFF -DCLANG_ENABLE_CIR=OFF
    ninja -C compiler -j"$jobs" clang clang-resource-headers
    [[ -e compiler/bin/clang++ ]] || ln -s clang compiler/bin/clang++
    clang="$dest/compiler/bin/clang"
  fi
  [[ -x "$clang" && -x "$(dirname "$clang")/clang++" ]]
  "$clang" --version | grep -F "$rev"
  "$(dirname "$clang")/clang++" --version | grep -F "$rev"
fi
cmake -S source/llvm -B build "${common[@]}" -DLLVM_ENABLE_ASSERTIONS=ON \
  "-DLLVM_ENABLE_PROJECTS=bolt;lld" -DBOLT_ENABLE_RUNTIME=ON \
  -DLLVM_VC_REVISION="$rev" -DLLVM_VC_REPOSITORY=https://github.com/llvm/llvm-project.git \
  -DLLVM_INCLUDE_TESTS=ON "-DBOLT_CLANG_EXE=${clang:-/usr/bin/clang-18}"
check() {
  local tag=$1
  ninja -C build -j"$jobs" llvm-bolt 2>&1 | tee "logs/$tag-build.log"
  build/bin/llvm-bolt --version | grep -F "$rev"
  test -s build/lib/libbolt_rt_instr.a
  if (( tests )); then
    ninja -C build -j"$jobs" check-bolt 2>&1 | tee "logs/$tag-lit.log"
  fi
}
check stock
cp build/bin/llvm-bolt official/bin/
cp build/lib/libbolt_rt_instr.a official/lib/
(cd source && git apply --whitespace=error-all "$patch")
check hot
bash "$base/scripts/verification/eh/build.sh" "$dest/fixtures"
clang-18 -std=c11 -Wall -Wextra -Werror -O2 "$base/scripts/benchmark/time-one.c" -o "$dest/fixtures/time-one"
build/bin/llvm-bolt --help | grep -F -- '--inline-hot-leaves'
printf 'Ready. Set BOLT_TOOLROOT=%q before running test.sh.\n' "$dest"
