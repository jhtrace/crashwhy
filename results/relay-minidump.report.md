## Thread triage: 44 threads, 34 groups, 0 idle
Your modules (frames marked `>`): 04aabc0a78ac019cf9454389977116d2_le64, 06e3ba13fd206746404b04ba2a1b26d5_le64, 0bd3dc0958fa2205aaaa8ebb13e2872b_le64, 0c9eb80ebd1c36541ebe2852d3bb0c49_le64, 0d8c3b2ac0904cb8a57a757ad11a4a08_le64, 1090a2283ecc7b0e33fab95330d7dd6d_le64, 137f25d7b2799eb194ac7b3b665dea09_le64, 14a5e22175779b556eaa434240950366_le64, 16c2fda60d1b4b719f4b3d06fd951d25_le64, 1ac9eb803944fde146138c791f5cc56a_le64, 2171a34dccabdb6bcbbc728186263178_le64, 22368d551a680bfe5a62c02760edf4ea_le64 and 206 more
- 04aabc0a78ac019cf9454389977116d2_le64: built unavailable (00000000), /var/cache/fontconfig/04aabc0a78ac019cf9454389977116d2-le64.cache-7
- 06e3ba13fd206746404b04ba2a1b26d5_le64: built unavailable (00000000), /home/parallels/.cache/fontconfig/06e3ba13fd206746404b04ba2a1b26d5-le64.cache-7
- 0bd3dc0958fa2205aaaa8ebb13e2872b_le64: built unavailable (00000000), /var/cache/fontconfig/0bd3dc0958fa2205aaaa8ebb13e2872b-le64.cache-7
- 0c9eb80ebd1c36541ebe2852d3bb0c49_le64: built unavailable (00000000), /var/cache/fontconfig/0c9eb80ebd1c36541ebe2852d3bb0c49-le64.cache-7
- 0d8c3b2ac0904cb8a57a757ad11a4a08_le64: built unavailable (00000000), /var/cache/fontconfig/0d8c3b2ac0904cb8a57a757ad11a4a08-le64.cache-7

### Event: Unknown exception (00000004) on thread 0 (tid 5771)
Stack at the exception (`.ecxr`), with the variables of your frames:
  > electron+0x1efa0
  > electron+0x3acf5e7
    0x00002c68`93c8b927
    0x00007ffd`c1c72470
    0x0000332a`fed686c0
    0x0000332a`feb34000
    0x00007ffd`c1c723c0
    0xffffff00`00000000
    0x0000332a`feb34000
    0x1
    0x5784490
  > electron+0x3acf570
    0x00007ffd`c1c723c0
  > libnode_7fbde67b1000+0x2e257c
    ... 8 more frames

### Threads worth a look, most suspicious first
1. 10 threads (18-19, 24, 26, 32-33, 36, 41-43): running in your code
    > libpthread_2_27+0xded9
2. 2 threads (25, 27): running in your code
    > libpthread_2_27+0xd9f3
3. 1 thread (1): running in your code
    > libc_2_27+0x114bf9
      0x0000332a`fea9eae0
4. 1 thread (2): running in your code
    > libc_2_27+0x114bf9
      0x2
      0x0000332a`feb117d0
      0x0000332a`feb14b00
      0x2
      0x0000332a`feb117d0
    > libglib_2_0_so_0_5600+0x4c5c9
      0x4
      0x00000001`c1c72070
      0xffffffff`7fffffff
      0x69d66687`f6b34100
      0x0000332a`fea26ad0
      0x0000332a`feb14b00
      0x1
      ... 1 more frames
5. 1 thread (3): running in your code
    > libc_2_27+0x114bf9
      0x0000332a`feb1ac8c
      0x0000332a`ff45a460
      0x0000332a`feb14c60
      0x3
      0x0000332a`ff45a460
    > libglib_2_0_so_0_5600+0x4c5c9
6. 1 thread (4): running in your code
    > libpthread_2_27+0xd9f3
      0x24
      0x81
      0x0000332a`fea47158
      0x00007fbd`d3dd1a60
      0x00000080`00000000
      0x00007fbd`d3dd1a80
7. 1 thread (5): running in your code
    > libpthread_2_27+0xd9f3
      0x22
      0x81
      0x0000332a`fea47158
      0x00007fbd`d35d0a60
      0x00000080`00000000
      0x00007fbd`d35d0a80
8. 1 thread (6): running in your code
    > libpthread_2_27+0xd9f3
      0x23
      0x81
      0x0000332a`fea47158
      0x00007fbd`d2dcfa60
      0x00000080`00000000
      0x00007fbd`d2dcfa80
9. 1 thread (7): running in your code
    > libpthread_2_27+0x106d6
10. 1 thread (8): running in your code
    > libpthread_2_27+0xd9f3
      0x14
      0x00000001`00000081
      0x00007fbd`e7527c0c
      0x00007fbd`d25ceaa0
      0x00000080`00000000
      0x00007fbd`d25ceac0
      0x1
11. 1 thread (9): running in your code
    > libpthread_2_27+0xd9f3
      0x15
      0x00000001`00000081
      0x00007fbd`e7527c0c
      0x00007fbd`d1dcdaa0
      0x00000080`00000000
      0x00007fbd`d1dcdac0
      0x1
12. 1 thread (10): running in your code
    > libpthread_2_27+0xd9f3
      0x17
      0x00000001`00000081
      0x00007fbd`e7527c0c
      0x00007fbd`d15ccaa0
      0x00000080`00000000
      0x00007fbd`d15ccac0
      0x1
... and 21 more groups:
- 1 x running in your code in libpthread_2_27+0xd9f3 (11)
- 1 x running in your code in libc_2_27+0x121bb7 (12)
- 1 x running in your code in libc_2_27+0x121bb7 (13)
- 1 x running in your code in libc_2_27+0x121bb7 (14)
- 1 x running in your code in libpthread_2_27+0x11384 (15)
- 1 x running in your code in libc_2_27+0x11703f (16)
- 1 x running in your code in libc_2_27+0x121bb7 (17)
- 1 x running in your code in libpthread_2_27+0xded9 (20)
- 1 x running in your code in libpthread_2_27+0xded9 (21)
- 1 x running in your code in libpthread_2_27+0xded9 (22)
- 1 x running in your code in libpthread_2_27+0xded9 (23)
- 1 x running in your code in libpthread_2_27+0xd9f3 (28)
- 1 x running in your code in libpthread_2_27+0xded9 (29)
- 1 x running in your code in libc_2_27+0x114bf9 (30)
- 1 x running in your code in libpthread_2_27+0x106d6 (31)
- 1 x running in your code in libc_2_27+0x114bf9 (34)
- 1 x running in your code in libc_2_27+0x121bb7 (35)
- 1 x running in your code in libpthread_2_27+0xded9 (37)
- 1 x running in your code in libpthread_2_27+0xded9 (38)
- 1 x running in your code in libc_2_27+0x11b839 (39)
- 1 x running in your code in libpthread_2_27+0xded9 (40)

### Limits of this summary
- No symbols for electron, electron_200000, libc_2_27, libglib_2_0_so_0_5600, libnode_7fbde67b1000, libpthread_2_27, libpulse_so_0_20: its frames show only the module name, so different code paths in it can fall into one group. Add its PDB folder with symbols_path.
- `!locks` is not available in this debugger; lock owners and deadlocks are not reported. Add the Microsoft symbol server to the symbol path.

### Next commands
- `.ecxr; kP` - the faulting thread 0's stack with parameter values
- `~18s; kP` - running in your code (thread 18), with parameter values
- `~25s; kP` - running in your code (thread 25), with parameter values
- `~1s; kP` - running in your code (thread 1), with parameter values
- `~2s; kP` - running in your code (thread 2), with parameter values
- `~3s; kP` - running in your code (thread 3), with parameter values
- `~4s; kP` - running in your code (thread 4), with parameter values
- `~5s; kP` - running in your code (thread 5), with parameter values
