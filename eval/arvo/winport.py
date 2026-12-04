"""Build one ARVO bug on Windows with MSVC (the library at the commit before its fix, the
OSS-Fuzz harness, and a small driver that feeds the PoC once), so the same real bug can
crash a Windows program. Run from a Developer Command Prompt (cl.exe on PATH).

    python winport.py <localId> <meta.json> <port dir> <work dir> <out dir>

Writes <out dir>/<localId>/<target>.exe and .pdb; the caller runs it on <port dir>/poc.
"""
import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

DRIVER = r'''
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size);
#ifdef HAS_INIT
int LLVMFuzzerInitialize(int *argc, char ***argv);
#endif
int main(int argc, char **argv) {
    FILE *f = fopen(argv[1], "rb");
    long n;
    uint8_t *buf;
    if (!f) return 2;
    fseek(f, 0, SEEK_END); n = ftell(f); fseek(f, 0, SEEK_SET);
    buf = (uint8_t *)malloc(n ? n : 1);
    fread(buf, 1, n, f); fclose(f);
#ifdef HAS_INIT
    LLVMFuzzerInitialize(&argc, &argv);
#endif
    LLVMFuzzerTestOneInput(buf, (size_t)n);
    free(buf);
    return 0;
}
'''


def g(root, *pats, exclude=()):
    out = []
    for p in pats:
        out += sorted(glob.glob(os.path.join(root, p), recursive=True))
    return [f for f in out if not any(x in f.replace("\\", "/") for x in exclude)]


def recipe(project, target, repo, port, zlib):
    """(sources, include dirs, defines, setup steps) for each supported project."""
    if project == "lz4":
        return (g(repo, "lib/*.c") + g(repo, "ossfuzz/lz4_helpers.c", "ossfuzz/fuzz_data_producer.c")
                + [os.path.join(repo, "ossfuzz", target + ".c")], [repo + "/lib", repo + "/ossfuzz"], [])
    if project == "lcms":
        return (g(repo, "src/*.c") + [os.path.join(port, target + ".c")], [repo + "/include", repo + "/src"], [])
    if project == "croaring":
        h = os.path.join(port, target + ".cc")
        if not os.path.exists(h):
            h = os.path.join(repo, "fuzz", target + ".cc")
        return g(repo, "src/**/*.c") + [h], [repo + "/include", repo, repo + "/cpp"], []
    if project == "pcre2":
        s = repo + "/src"
        shutil.copy(s + "/config.h.generic", s + "/config.h")
        if not os.path.exists(s + "/pcre2.h"):
            shutil.copy(s + "/pcre2.h.generic", s + "/pcre2.h")
        shutil.copy(s + "/pcre2_chartables.c.dist", s + "/pcre2_chartables.c")
        skip = ("jit_test", "jit_match", "jit_misc", "printint", "demo", "grep", "pcre2test", "posix",
                "dftables", "ucptables")
        return (g(s, "pcre2_*.c", exclude=skip), [s],
                ["HAVE_CONFIG_H", "PCRE2_CODE_UNIT_WIDTH=8", "PCRE2_STATIC", "SUPPORT_UNICODE",
                 "MATCH_LIMIT=1000", "MATCH_LIMIT_DEPTH=1000", "NEVER_BACKSLASH_C"])
    if project == "libpng":
        shutil.copy(repo + "/scripts/pnglibconf.h.prebuilt", repo + "/pnglibconf.h")
        return (g(repo, "png*.c", exclude=("pngtest",)) + g(zlib, "*.c", exclude=("example",))
                + [repo + "/contrib/oss-fuzz/libpng_read_fuzzer.cc"], [repo, zlib], [])
    if project == "h3":
        ver = Path(repo, "VERSION").read_text().strip().split(".")
        inc = repo + "/src/h3lib/include"
        text = Path(inc, "h3api.h.in").read_text()
        for k, v in zip(("MAJOR", "MINOR", "PATCH"), ver):
            text = text.replace("@H3_VERSION_%s@" % k, v)
        Path(inc, "h3api.h").write_text(text)
        return (g(repo, "src/h3lib/lib/*.c") + [repo + "/src/apps/fuzzers/%s.c" % target],
                [inc, repo + "/src/apps/applib/include"], ["H3_PREFIX=", "H3_USE_LIBFUZZER=1"])
    if project == "hunspell":
        os.makedirs("C:/tmp", exist_ok=True)
        return (g(repo, "src/hunspell/*.cxx") + [repo + "/src/tools/%s.cxx" % target],
                [repo + "/src/hunspell", repo + "/src"], ["HUNSPELL_STATIC"])
    return None


def main():
    lid, meta, port, work, out = sys.argv[1], json.loads(Path(sys.argv[2]).read_text())[sys.argv[1]], sys.argv[3], Path(sys.argv[4]), Path(sys.argv[5])
    project, target = meta["project"], meta["fuzz_target"]
    fix = (meta["fix_commit"] or "").split()[0]
    repo = str(work / (project + "-" + lid))
    subprocess.run(["git", "clone", "-q", "--filter=blob:none", meta["repo_addr"], repo], check=True)
    subprocess.run(["git", "-C", repo, "checkout", "-q", fix + "~1"], check=True)
    zlib = str(work / "zlib")
    if project == "libpng" and not os.path.isdir(zlib):
        subprocess.run(["git", "clone", "-q", "--depth=1", "-b", "v1.3.1", "https://github.com/madler/zlib", zlib], check=True)
    r = recipe(project, target, repo, port, zlib)
    if r is None:
        print("no recipe for", project)
        return 1
    srcs, incs, defs = r
    dst = out / lid
    dst.mkdir(parents=True, exist_ok=True)
    drv = dst / "driver.c"
    drv.write_text(DRIVER)
    has_init = any("LLVMFuzzerInitialize" in Path(s).read_text(errors="replace") for s in srcs[-1:])
    args = ["cl", "/nologo", "/Zi", "/O2", "/MD", "/EHsc", "/W0", "/D_CRT_SECURE_NO_WARNINGS",
            "/D_CRT_NONSTDC_NO_WARNINGS", "/DWIN32", "/D_WIN32"]
    args += ["/I" + i for i in incs] + ["/D" + d for d in defs]
    if has_init:
        args.append("/DHAS_INIT")
    for s in srcs:
        args += ["/Tp" + s] if s.endswith((".cc", ".cpp", ".cxx")) else ["/Tc" + s]
    args += ["/Tc" + str(drv), "/Fe" + str(dst / (target + ".exe")), "/Fo" + str(dst) + "\\",
             "/Fd" + str(dst / (target + ".pdb")), "/link", "/DEBUG", "/INCREMENTAL:NO"]
    p = subprocess.run(args, capture_output=True, text=True)
    (dst / "build.log").write_text(p.stdout + p.stderr)
    print(project, target, "build rc", p.returncode, (p.stdout + p.stderr)[-1500:] if p.returncode else "")
    for f in dst.glob("*.obj"):
        f.unlink()
    return p.returncode


if __name__ == "__main__":
    sys.exit(main())
