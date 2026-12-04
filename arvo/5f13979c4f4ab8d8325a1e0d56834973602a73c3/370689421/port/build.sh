
export CXXFLAGS="$CFLAGS"
mkdir -p mybuild
pushd mybuild/
cmake -DSHARED_LIBS=OFF -DBUILD_FUZZ=ON -DBoost_USE_STATIC_LIBS=ON ../.
make -j$(nproc) --ignore-errors
cp fuzz/fuzz-* $OUT/
popd
cp fuzz/*zip $OUT/
