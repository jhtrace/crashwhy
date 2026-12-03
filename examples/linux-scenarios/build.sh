#!/bin/sh
# Builds fabd (our daemon), plugin.so (our plugin) and libvendor.so (someone else's,
# stripped) into $1 (default: out/).
set -e
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-out}
mkdir -p "$out"
cc -O2 -fPIC -shared ${EXTRA_CFLAGS} -o "$out/libvendor.so" "$here/vendor.c"
strip "$out/libvendor.so"
cc -O2 -g ${EXTRA_CFLAGS} -fPIC -shared -o "$out/plugin.so" "$here/plugin.c"
c++ -O2 -g ${EXTRA_CFLAGS} -std=c++17 -pthread -o "$out/fabd" "$here/app.cpp" -L"$out" -lvendor -ldl -Wl,-rpath,'$ORIGIN' -rdynamic
