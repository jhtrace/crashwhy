export DEPS_PATH=$SRC/deps
mkdir -p $DEPS_PATH
cd $SRC/x265/build/linux
cmake -G "Unix Makefiles"     -DCMAKE_C_COMPILER=$CC -DCMAKE_CXX_COMPILER=$CXX     -DCMAKE_C_FLAGS="$CFLAGS" -DCMAKE_CXX_FLAGS="$CXXFLAGS"     -DCMAKE_INSTALL_PREFIX="$DEPS_PATH"     -DENABLE_SHARED:bool=off     ../../source
make clean
make -j$(nproc) x265-static
make install
cd $SRC/libde265
./autogen.sh
./configure     --prefix="$DEPS_PATH"     --disable-shared     --enable-static     --disable-dec265     --disable-sherlock265     --disable-hdrcopy     --disable-enc265     --disable-acceleration_speed
make clean
make -j$(nproc)
make install
mkdir -p $SRC/aom/build/linux
cd $SRC/aom/build/linux
cmake -G "Unix Makefiles"   -DCMAKE_C_COMPILER=$CC -DCMAKE_CXX_COMPILER=$CXX   -DCMAKE_C_FLAGS="$CFLAGS" -DCMAKE_CXX_FLAGS="$CXXFLAGS"   -DCMAKE_INSTALL_PREFIX="$DEPS_PATH"   -DENABLE_SHARED:bool=off -DCONFIG_PIC=1   -DENABLE_EXAMPLES=0 -DENABLE_DOCS=0 -DENABLE_TESTS=0   -DCONFIG_SIZE_LIMIT=1   -DDECODE_HEIGHT_LIMIT=12288 -DDECODE_WIDTH_LIMIT=12288   -DDO_RANGE_CHECK_CLAMP=1   -DAOM_MAX_ALLOCABLE_MEMORY=536870912   -DAOM_TARGET_CPU=generic   ../../
make clean
make -j$(nproc)
make install
rm -f $DEPS_PATH/lib/*.so
rm -f $DEPS_PATH/lib/*.so.*
cd $SRC/libheif
mkdir build
cd build
cmake .. --preset=fuzzing       -DFUZZING_COMPILE_OPTIONS=""       -DFUZZING_LINKER_OPTIONS="$LIB_FUZZING_ENGINE"       -DFUZZING_C_COMPILER=$CC -DFUZZING_CXX_COMPILER=$CXX       -DWITH_DEFLATE_HEADER_COMPRESSION=OFF
make -j$(nproc)
cp fuzzing/*_fuzzer $OUT
cp ../fuzzing/data/dictionary.txt $OUT/box-fuzzer.dict
cp ../fuzzing/data/dictionary.txt $OUT/file-fuzzer.dict
zip -r $OUT/file-fuzzer_seed_corpus.zip ../fuzzing/data/corpus/*.heic
