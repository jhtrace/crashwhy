
cd pcre2
./autogen.sh
./configure --enable-fuzz-support --enable-never-backslash-C --with-match-limit=1000 --with-match-limit-recursion=1000
make -j$(nproc) clean
make -j$(nproc) all
$CXX $CXXFLAGS -o $OUT/pcre2_fuzzer     -lFuzzingEngine .libs/libpcre2-fuzzsupport.a .libs/libpcre2-8.a
