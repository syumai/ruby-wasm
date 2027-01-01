# CRuby ships BigDecimal as a bundled gem.
mkdir -p .wasmify/decimal .wasmify/yaml
tar xf ruby-src/gems/bigdecimal-4.1.4.gem -C .wasmify/decimal data.tar.gz
tar xzf .wasmify/decimal/data.tar.gz -C .wasmify/decimal
for file in bigdecimal missing; do
    decimal_flags=()
    if [ "$file" = bigdecimal ]; then
        decimal_flags=(-include wasi_bigdecimal.h)
    fi
    compile "${decimal_flags[@]}" -DBIGDECIMAL_USE_VP_TEST_METHODS -DHAVE_LABS -DHAVE_LLABS -DHAVE_ISFINITE -DHAVE_RB_RATIONAL_NUM -DHAVE_RB_RATIONAL_DEN -DHAVE_RB_COMPLEX_REAL -DHAVE_RB_COMPLEX_IMAG -DHAVE_RB_OPTS_EXCEPTION_P -DHAVE_RB_CATEGORY_WARN -DHAVE_CONST_RB_WARN_CATEGORY_DEPRECATED -DHAVE_RUBY_ATOMIC_H -DHAVE_RUBY_INTERNAL_HAS_BUILTIN_H -DHAVE_RUBY_INTERNAL_STATIC_ASSERT_H ".wasmify/decimal/ext/bigdecimal/$file.c" -o ".wasmify/ext/decimal_$file.o"
done
if [ ! -f .wasmify/yaml.tar.gz ]; then
    curl -fLsS --retry 3 https://pyyaml.org/download/libyaml/yaml-0.2.5.tar.gz -o .wasmify/yaml.tar.gz
fi
echo 'c642ae9b75fee120b2d96c712538bd2cf283228d2337df2cf2988e3c02678ef4  .wasmify/yaml.tar.gz' | shasum -a 256 -c -
tar xf .wasmify/yaml.tar.gz --strip-components=1 -C .wasmify/yaml
for file in .wasmify/yaml/src/*.c ruby-src/ext/psych/*.c; do
    compile -I.wasmify/yaml/include -Iruby-src/ext/psych -DYAML_VERSION_MAJOR=0 -DYAML_VERSION_MINOR=2 -DYAML_VERSION_PATCH=5 '-DYAML_VERSION_STRING="0.2.5"' "$file" -o ".wasmify/ext/${file##*/}.o"
done
compile -DHAVE_RB_EXT_RACTOR_SAFE ruby-src/ext/cgi/escape/escape.c -o .wasmify/ext/cgi_escape.o
compile '-DSYSCONFDIR="/etc"' ruby-src/ext/etc/etc.c -o .wasmify/ext/etc.o
for file in objspace objspace_dump object_tracing; do
    compile "ruby-src/ext/objspace/$file.c" -o ".wasmify/ext/$file.o"
done
for file in ripper ripper_init eventids1 eventids2; do
    compile -DRIPPER -Iruby-src/ext/ripper "ruby-src/ext/ripper/$file.c" -o ".wasmify/ext/$file.o"
done
for enc in encdb utf_16be utf_16le utf_32be utf_32le iso_8859_1 windows_1252 euc_jp windows_31j shift_jis big5 cesu_8 cp949 emacs_mule euc_kr euc_tw gb18030 gb2312 gbk iso_8859_2 iso_8859_3 iso_8859_4 iso_8859_5 iso_8859_6 iso_8859_7 iso_8859_8 iso_8859_9 iso_8859_10 iso_8859_11 iso_8859_13 iso_8859_14 iso_8859_15 iso_8859_16 koi8_r koi8_u windows_1250 windows_1251 windows_1253 windows_1254 windows_1257; do
    compile -DONIG_ENC_REGISTER=rb_enc_register "ruby-src/enc/$enc.c" -o ".wasmify/ext/$enc.o"
done
for trans in transdb escape utf_16_32 single_byte japanese japanese_euc japanese_sjis iso2022 big5 cesu_8 chinese gb18030 gbk korean; do
    compile -DEXTSTATIC=1 "ruby-src/enc/trans/$trans.c" -o ".wasmify/ext/trans_$trans.o"
done
if [ ! -f .wasmify/zlib.tar.gz ]; then
    curl -fLsS --retry 3 https://zlib.net/fossils/zlib-1.3.1.tar.gz -o .wasmify/zlib.tar.gz
fi
echo '9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23  .wasmify/zlib.tar.gz' | shasum -a 256 -c -
mkdir -p .wasmify/zlib
tar xf .wasmify/zlib.tar.gz --strip-components=1 -C .wasmify/zlib
for file in adler32 crc32 deflate infback inffast inflate inftrees trees zutil compress uncompr; do
    compile -DHAVE_UNISTD_H -I.wasmify/zlib ".wasmify/zlib/$file.c" -o ".wasmify/ext/z_$file.o"
done
compile -I.wasmify/zlib -DOS_CODE=OS_UNIX -DHAVE_CRC32_COMBINE -DHAVE_ADLER32_COMBINE -DHAVE_TYPE_Z_CRC_T -DHAVE_ZLIB_SIZE_T_FUNCS ruby-src/ext/zlib/zlib.c -o .wasmify/ext/zlib.o

# Use the upstream ndbm binding with the public domain SDBM backend.
extract_dbm_sources() {
    local gem="$1" digest="$2" dest=".wasmify/$1"
    shift 2
    if [ ! -f "$dest.gem" ]; then
        curl -fsSL --retry 3 "https://rubygems.org/gems/$gem.gem" -o "$dest.gem.tmp"
        mv "$dest.gem.tmp" "$dest.gem"
    fi
    echo "$digest  $dest.gem" | shasum -a 256 -c -
    mkdir -p "$dest"
    tar xOf "$dest.gem" data.tar.gz | tar xzf - -C "$dest" "$@"
}
extract_dbm_sources dbm-1.1.0 3bbc86d4bd84f464de4c9bcf2c3b897001239c2368e980fe0b797c175ee107fc ext/dbm/dbm.c
extract_dbm_sources sdbm-1.0.0 e79f74343ed20d3a474b7957113544ee408b17dd2f6c664a9d5f89bd297e5060 ext/sdbm/_sdbm.c ext/sdbm/sdbm.h
src=.wasmify/sdbm-1.0.0/ext/sdbm
compile -include wasi_sdbm.h "$src/_sdbm.c" -o .wasmify/ext/_sdbm.o
flags=()
for fn in close fetch delete store firstkey nextkey clearerr error dirfno pagfno; do
    flags+=("-Ddbm_$fn=sdbm_$fn")
done
compile "-I$src" -include wasi_dbm.h -Ddbm_open=ndbm_open_wasi '-DDBM_HDR="sdbm.h"' \
    -DSIZEOF_DATUM_DSIZE=4 "-DDBM_SIZEOF_DBM=sizeof(DBM)" -DTYPEOF_DATUM_DSIZE=int \
    "${flags[@]}" .wasmify/dbm-1.1.0/ext/dbm/dbm.c -o .wasmify/ext/dbm.o
