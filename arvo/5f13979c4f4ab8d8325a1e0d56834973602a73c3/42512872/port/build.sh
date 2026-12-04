build_dir=$WORK/build
rm -rf ${build_dir}
mkdir -p ${build_dir}
pushd ${build_dir}
if [[ $CFLAGS = *sanitize=memory* ]]; then
  extra_c_flags='-DVPX_MAX_ALLOCABLE_MEMORY=536870912'
else
  extra_c_flags='-DVPX_MAX_ALLOCABLE_MEMORY=1073741824'
fi
LDFLAGS="$CXXFLAGS" LD=$CXX $SRC/libvpx/configure     --enable-vp9-highbitdepth     --disable-unit-tests     --disable-examples     --size-limit=12288x12288     --extra-cflags="${extra_c_flags}"     --disable-webm-io     --enable-debug     --disable-vp8-encoder     --disable-vp9-encoder
make -j$(nproc) all
popd
fuzzer_src_name=vpx_dec_fuzzer
fuzzer_decoders=( 'vp9' 'vp8' )
for decoder in "${fuzzer_decoders[@]}"; do
  fuzzer_name=${fuzzer_src_name}"_"${decoder}
  $CXX $CXXFLAGS -std=c++11     -DDECODER=${decoder}     -I$SRC/libvpx     -I${build_dir}     -Wl,--start-group     $LIB_FUZZING_ENGINE     $SRC/libvpx/examples/${fuzzer_src_name}.cc -o $OUT/${fuzzer_name}     ${build_dir}/libvpx.a     -Wl,--end-group
  cp $SRC/vpx_fuzzer_seed_corpus.zip $OUT/${fuzzer_name}_seed_corpus.zip
  cp $SRC/vpx_dec_fuzzer.dict $OUT/${fuzzer_name}.dict
done
