cmake CMakeLists.txt -G "Ninja" -DBUILD_SHARED_LIBS=OFF -DASSIMP_BUILD_ZLIB=ON                                 -DASSIMP_BUILD_TESTS=OFF -DASSIMP_BUILD_ASSIMP_TOOLS=OFF                                 -DASSIMP_BUILD_SAMPLES=OFF
cmake --build .
$CXX $CXXFLAGS $LIB_FUZZING_ENGINE -std=c++11 -I$SRC/assimp/include 		fuzz/assimp_fuzzer.cc -o $OUT/assimp_fuzzer  		./lib/libassimp.a ./contrib/zlib/libzlibstatic.a
