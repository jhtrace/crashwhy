
if [ "$SANITIZER" = undefined ]; then
    export CFLAGS="$CFLAGS -fsanitize=integer -fno-sanitize-recover=integer"
    export CXXFLAGS="$CXXFLAGS -fsanitize=integer -fno-sanitize-recover=integer"
fi
if [ "$SANITIZER" = memory ]; then
    CRYPTO_CONF=--without-crypto
    CRYPTO_LIBS=
else
    CRYPTO_CONF=--with-crypto
    CRYPTO_LIBS=-lgcrypt
fi
cd ../libxml2
./autogen.sh     --disable-shared     --without-c14n     --without-push     --without-python     --without-reader     --without-regexps     --without-sax1     --without-schemas     --without-schematron     --without-valid     --without-writer     --without-zlib     --without-lzma
make -j$(nproc) V=1
cd ../libxslt
./autogen.sh     --with-libxml-src=../libxml2     --disable-shared     --without-python     $CRYPTO_CONF     --without-debug     --without-debugger     --without-profiler
make -j$(nproc) V=1
cd tests/fuzz
rm -rf seed
make fuzz.o
for fuzzer in xpath xslt; do
    make $fuzzer.o
    $CXX $CXXFLAGS         $fuzzer.o fuzz.o         -o $OUT/$fuzzer         $LIB_FUZZING_ENGINE         ../../libexslt/.libs/libexslt.a ../../libxslt/.libs/libxslt.a         ../../../libxml2/.libs/libxml2.a         $CRYPTO_LIBS
    [ -e seed/$fuzzer ] || make seed/$fuzzer.stamp
    zip -j $OUT/${fuzzer}_seed_corpus.zip seed/$fuzzer/*
done
cp *.dict $OUT/
