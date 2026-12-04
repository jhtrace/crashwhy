cp $SRC/libraw_cr2_fuzzer_seed_corpus.zip     $SRC/libraw_nef_fuzzer_seed_corpus.zip     $SRC/libraw_raf_fuzzer_seed_corpus.zip     $OUT/
autoreconf --install
./configure --disable-examples
make
$CXX $CXXFLAGS -std=c++11 -Ilibraw     $SRC/libraw_fuzzer.cc -o $OUT/libraw_fuzzer     $LIB_FUZZING_ENGINE -lz lib/.libs/libraw.a
$CXX $CXXFLAGS -std=c++11 -Ilibraw     $SRC/libraw_fuzzer.cc -o $OUT/libraw_cr2_fuzzer     $LIB_FUZZING_ENGINE -lz lib/.libs/libraw.a
$CXX $CXXFLAGS -std=c++11 -Ilibraw     $SRC/libraw_fuzzer.cc -o $OUT/libraw_nef_fuzzer     $LIB_FUZZING_ENGINE -lz lib/.libs/libraw.a
$CXX $CXXFLAGS -std=c++11 -Ilibraw     $SRC/libraw_fuzzer.cc -o $OUT/libraw_raf_fuzzer     $LIB_FUZZING_ENGINE -lz lib/.libs/libraw.a
