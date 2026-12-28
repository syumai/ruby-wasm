#!/usr/bin/env bash
set -eu
archive=.wasmify/ruby-4.1.0.tar.xz
if [ ! -f "$archive" ]; then
    curl -fSL --retry 3 https://cache.ruby-lang.org/pub/ruby/4.1/ruby-4.1.0.tar.xz -o "$archive"
fi
echo "8376efd7f7bc01d7ab3af91da06f84eac2116092a06f1d01123eef4c0aba0236  $archive" | shasum -a 256 -c -
rm -rf ruby-src
mkdir ruby-src
tar xf "$archive" --strip-components=1 -C ruby-src
cmp ruby-src/COPYING LICENSE-RUBY
cmp ruby-src/BSDL LICENSE-BSDL
for notice in COPYING COPYING.ja BSDL LEGAL GPL; do
    cmp "ruby-src/$notice" "licenses/$notice"
done
patch -d ruby-src -p1 < wasi.patch
bash config.sh
