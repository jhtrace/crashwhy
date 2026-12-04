
export AFL_LLVM_INSTRUMENT=CLASSIC,CTX-2
export AFL_ENABLE_CMPLOG=0
export AFL_LAF_CHANCE=30
if [ "$SANITIZER" = undefined ]; then
    export CFLAGS="$CFLAGS -fno-sanitize=unsigned-integer-overflow"
    export CXXFLAGS="$CXXFLAGS -fno-sanitize=unsigned-integer-overflow"
fi
cd binutils-gdb
cd binutils
sed -i 's/vfprintf (stderr/\/\//' elfcomm.c
sed -i 's/fprintf (stderr/\/\//' elfcomm.c
cd ../
./configure --disable-gdb --disable-gdbserver --disable-gdbsupport 	    --disable-libdecnumber --disable-readline --disable-sim 	    --disable-libbacktrace --disable-gas --disable-ld --disable-werror       --enable-targets=all
make clean
make MAKEINFO=true && true
if ([ -f ./libctf/.libs/libctf.a ]); then
  mkdir fuzz
  cp ../fuzz_*.c fuzz/
  cd fuzz
  LIBS="../opcodes/libopcodes.a ../libctf/.libs/libctf.a ../bfd/libbfd.a ../zlib/libz.a ../libiberty/libiberty.a"
  for i in fuzz_disassemble fuzz_bfd fuzz_bfd_ext; do
      $CC $CFLAGS -I ../include -I ../bfd -I ../opcodes -c $i.c -o $i.o
      $CXX $CXXFLAGS $i.o -o $OUT/$i $LIB_FUZZING_ENGINE -Wl,--start-group ${LIBS} -Wl,--end-group
  done
  if [ -n "${OSS_FUZZ_CI-}" ]
  then
    echo "Skipping specialised disassembly fuzzers in CI"
  else
    for ARCH_TARGET in bfd_arch_arm bfd_arch_mips bfd_arch_i386 bfd_arch_arc bfd_arch_csky bfd_arch_mep; do
        $CC $CFLAGS -I ../include -I ../bfd -I ../opcodes -c fuzz_disas_ext.c -DFUZZ_TARGET_ARCH=$ARCH_TARGET           -o fuzz_disas_ext-$ARCH_TARGET.o
        $CXX $CXXFLAGS fuzz_disas_ext-$ARCH_TARGET.o -o $OUT/fuzz_disas_ext-$ARCH_TARGET $LIB_FUZZING_ENGINE           -Wl,--start-group ${LIBS} -Wl,--end-group
    done
  fi
  cd ../binutils
  cp ../../fuzz_*.c .
  sed 's/main (int argc/old_main (int argc, char **argv);\nint old_main (int argc/' readelf.c >> readelf.h
  sed 's/main (int ac/old_main32 (int ac, char **av);\nint old_main32 (int ac/' dlltool.c > fuzz_dlltool.h
  sed -i 's/copy_mian/copy_main/g' fuzz_dlltool.h
  for i in objdump nm objcopy windres strings addr2line; do
      sed -i 's/strip_main/strip_mian/g' $i.c
      sed -i 's/copy_main/copy_mian/g' $i.c
      sed 's/main (int argc/old_main32 (int argc, char **argv);\nint old_main32 (int argc/' $i.c > fuzz_$i.h
      sed -i 's/copy_mian/copy_main/g' fuzz_$i.h
  done
  for i in objdump readelf nm objcopy windres ranlib_simulation strings addr2line; do
      $CC $CFLAGS -DHAVE_CONFIG_H -DOBJDUMP_PRIVATE_VECTORS="" -I. -I../bfd -I./../bfd -I./../include         -I./../zlib -DLOCALEDIR="\"/usr/local/share/locale\""         -Dbin_dummy_emulation=bin_vanilla_emulation -W -Wall -MT         fuzz_$i.o -MD -MP -c -o fuzz_$i.o fuzz_$i.c
  done
  for i in dlltool; do
      $CC $CFLAGS -DHAVE_CONFIG_H -DOBJDUMP_PRIVATE_VECTORS="" -I. -I../bfd -I./../bfd -I./../include         -I./../zlib -DLOCALEDIR="\"/usr/local/share/locale\""         -DDLLTOOL_I386 -DDLLTOOL_DEFAULT_I386 -Dbin_dummy_emulation=bin_vanilla_emulation -W -Wall -MT         fuzz_$i.o -MD -MP -c -o fuzz_$i.o fuzz_$i.c
  done
  $CC $CFLAGS -DHAVE_CONFIG_H -DOBJDUMP_PRIVATE_VECTORS="" -DOBJDUMP_SAFE -I. -I../bfd -I./../bfd -I./../include     -I./../zlib -DLOCALEDIR="\"/usr/local/share/locale\""     -Dbin_dummy_emulation=bin_vanilla_emulation -W -Wall -MT     fuzz_objdump_safe.o -MD -MP -c -o fuzz_objdump_safe.o fuzz_objdump.c
  if ([ -f dwarf.o ] && [ -f elfcomm.o ] && [ -f version.o ]); then
    LINK_LIBS="-Wl,--start-group ${LIBS} -Wl,--end-group"
    OBJS="version.o unwind-ia64.o dwarf.o elfcomm.o"
    $CXX $CXXFLAGS $LIB_FUZZING_ENGINE -W -Wall -I./../zlib       -o $OUT/fuzz_readelf fuzz_readelf.o       ${OBJS}       ../libctf/.libs/libctf-nobfd.a -L/src/binutils-gdb/zlib -lz ../libiberty/libiberty.a
    OBJS="dwarf.o prdbg.o rddbg.o unwind-ia64.o debug.o stabs.o rdcoff.o bucomm.o version.o filemode.o elfcomm.o od-xcoff.o"
    $CXX $CXXFLAGS $LIB_FUZZING_ENGINE -I./../zlib       -o $OUT/fuzz_objdump fuzz_objdump.o ${OBJS} ${LINK_LIBS}
    $CXX $CXXFLAGS $LIB_FUZZING_ENGINE -I./../zlib       -o $OUT/fuzz_objdump_safe fuzz_objdump_safe.o ${OBJS} ${LINK_LIBS}
    OBJS="bucomm.o version.o filemode.o "
    $CXX $CXXFLAGS $LIB_FUZZING_ENGINE -I./../zlib       -o $OUT/fuzz_addr2line fuzz_addr2line.o ${OBJS} ${LINK_LIBS}
    OBJS="is-strip.o rename.o rddbg.o debug.o stabs.o rdcoff.o wrstabs.o bucomm.o version.o filemode.o"
    $CXX $CXXFLAGS $LIB_FUZZING_ENGINE -I./../zlib       -o $OUT/fuzz_objcopy fuzz_objcopy.o ${OBJS} ${LINK_LIBS}
    OBJS="bucomm.o version.o filemode.o"
    $CXX $CXXFLAGS $LIB_FUZZING_ENGINE -I./../zlib       -o $OUT/fuzz_nm fuzz_nm.o ${OBJS} ${LINK_LIBS}
    OBJS="defparse.o deflex.o bucomm.o version.o filemode.o"
    $CXX $CXXFLAGS $LIB_FUZZING_ENGINE -I./../zlib       -o $OUT/fuzz_dlltool fuzz_dlltool.o ${OBJS} ${LINK_LIBS}
    OBJS="resrc.o rescoff.o resbin.o rcparse.o rclex.o winduni.o resres.o bucomm.o version.o filemode.o"
    $CXX $CXXFLAGS $LIB_FUZZING_ENGINE -I./../zlib       -o $OUT/fuzz_windres fuzz_windres.o ${OBJS} ${LINK_LIBS}
    OBJS=""
    $CXX $CXXFLAGS $LIB_FUZZING_ENGINE -I./../zlib       -o $OUT/fuzz_ranlib_simulation fuzz_ranlib_simulation.o ${OBJS} ${LINK_LIBS}
    OBJS="bucomm.o version.o filemode.o"
    $CXX $CXXFLAGS $LIB_FUZZING_ENGINE -I./../zlib       -o $OUT/fuzz_strings fuzz_strings.o ${OBJS} ${LINK_LIBS}
  fi 
  if [ "$FUZZING_ENGINE" != 'afl' ]; then
    cd ../gas
    ./configure
    make
    sed 's/main (int argc/old_main32 (int argc, char **argv);\nint old_main32 (int argc/' as.c > fuzz_as.h
    rm as.o || true
    ar r libar.a *.o
    $CC $CFLAGS -DHAVE_CONFIG_H -I.  -I. -I. -I../bfd -I./config -I./../include -I./.. -I./../bfd         -DLOCALEDIR="\"/usr/local/share/locale\"" -I./../zlib -c $SRC/fuzz_as.c -o fuzz_as.o
    $CXX $CXXFLAGS $LIB_FUZZING_ENGINE -I./../zlib -o $OUT/fuzz_as ./fuzz_as.o         libar.a config/tc-i386.o config/obj-elf.o config/atof-ieee.o          ../opcodes/.libs/libopcodes.a ../bfd/.libs/libbfd.a         -L/src/binutils-gdb/zlib ../libiberty/libiberty.a -lz
  fi
  cd $SRC/
  mkdir corp
  cp $SRC/binutils-gdb/binutils/*.o ./corp/
  git clone https://github.com/DavidKorczynski/binary-samples $SRC/binary-samples
  cp $SRC/binary-samples/elf* $SRC/corp
  cp $SRC/binary-samples/Mach* $SRC/corp
  cp $SRC/binary-samples/pe* $SRC/corp
  cp $SRC/binary-samples/lib* $SRC/corp
  mkdir $SRC/tmp_archive
  cp $SRC/binutils-gdb/binutils/rename.o $SRC/tmp_archive/
  cp $SRC/binutils-gdb/binutils/is-ranlib.o $SRC/tmp_archive/
  cp $SRC/binutils-gdb/binutils/not-strip.o $SRC/tmp_archive/
  ar cr $SRC/seed_archive.a $SRC/tmp_archive/*.o
  mv $SRC/seed_archive.a ./corp/seed_archive.a
  zip -r -j $OUT/fuzz_readelf_seed_corpus.zip $SRC/corp
  cp $OUT/fuzz_readelf_seed_corpus.zip $OUT/fuzz_objdump_seed_corpus.zip
  cp $OUT/fuzz_readelf_seed_corpus.zip $OUT/fuzz_objdump_safe_seed_corpus.zip
  cp $OUT/fuzz_readelf_seed_corpus.zip $OUT/fuzz_nm_seed_corpus.zip
  cp $OUT/fuzz_readelf_seed_corpus.zip $OUT/fuzz_objcopy_seed_corpus.zip
  cp $OUT/fuzz_readelf_seed_corpus.zip $OUT/fuzz_bdf_seed_corpus.zip
  cp $OUT/fuzz_readelf_seed_corpus.zip $OUT/fuzz_windres_seed_corpus.zip
  cp $OUT/fuzz_readelf_seed_corpus.zip $OUT/fuzz_addr2line_seed_corpus.zip
  mkdir $SRC/bfd_ext_seeds
  echo "Joy!peffAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA" >> $SRC/bfd_ext_seeds/seed1
  zip -r $OUT/fuzz_bfd_ext_seed_corpus.zip $SRC/bfd_ext_seeds/
  for ft in readelf objcopy objdump dlltool disas_ext-bfd_arch_csky nm as windres objdump_safe ranlib_simulation addr2line; do
    echo "[libfuzzer]" > $OUT/fuzz_${ft}.options
    echo "detect_leaks=0" >> $OUT/fuzz_${ft}.options
  done
fi
