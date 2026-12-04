
./autogen.sh
make -j$(nproc) oss-fuzz
cd fuzz
for dir in *.in; do
    fuzzer=$(basename $dir .in)_fuzzer
    zip -rj "$OUT/${fuzzer}_seed_corpus.zip" "${dir}/"
done
