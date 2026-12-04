
mkdir build && cd build
cmake -DOATPP_BUILD_TESTS=OFF ../
make -j$(nproc)
$CXX $CXXFLAGS $LIB_FUZZING_ENGINE ../fuzzers/oatpp/json/ObjectMapper.cpp -o $OUT/fuzz_mapper     ./src/liboatpp.a -I../src
