./configure
make -j$(nproc) all
FUZZERS="cmsIT8_load_fuzzer cms_transform_fuzzer cms_overwrite_transform_fuzzer"
for F in $FUZZERS; do
    $CC $CFLAGS -c -Iinclude         $SRC/$F.c -o $SRC/$F.o
    $CXX $CXXFLAGS         $SRC/$F.o -o $OUT/$F         $LIB_FUZZING_ENGINE src/.libs/liblcms2.a
done
cp $SRC/icc.dict $SRC/*.options $OUT/
