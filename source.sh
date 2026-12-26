#!/usr/bin/env bash
set -eu
archive=.wasmify/ruby.tar.xz
if [ ! -f "$archive" ]; then
    curl -fSL --retry 3 https://cache.ruby-lang.org/pub/ruby/3.4/ruby-3.4.9.tar.xz -o "$archive"
fi
echo "4231c54072601a171faed1699f105985e9971c94cd382b78feb4eb44eec2dd1a  $archive" | shasum -a 256 -c -
rm -rf ruby-src
mkdir ruby-src
tar xf "$archive" --strip-components=1 -C ruby-src
patch -d ruby-src -p1 < wasi.patch
bash config.sh
