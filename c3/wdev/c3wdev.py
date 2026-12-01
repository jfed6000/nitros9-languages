#!/usr/bin/env python3
"""c3wdev - c3 on NitrOS-9 with wdev's assembler and linker (was, wlink)

Three steps, run from anywhere after "make rma" in c3/ (which builds c3's
host tools, its runtime and the RMA export of nitros9-c-libs in c3/.rma):

  c3wdev.py libs  --was WAS [--out DIR]
      assemble c3/.rma with was, as c3's on-target mklibs script does with
      rma, and merge the libraries: DIR/lib (cstart.r, clib.l, clibf.l,
      fp.l, sys.l, ...). merge is concatenation, so this is cat.

  c3wdev.py tools --was WAS --wlink WLINK [--out DIR]
      c3's OS-9 tools (c3, c3prep, c3comp1, c3comp2, c3optx), each source
      through the host c3prep | c3comp | c3optx, assembled by was and linked
      by wlink with DIR/lib's cstart.r, fp.l, clib.l and sys.l: DIR/cmds.
      The driver is compiled with -DWDEV, so on OS-9 it runs was and wlink.

  c3wdev.py disk  DSK --devsys DEVSYS [--fpo9 FPO9] [--out DIR]
      put them on a copy of a NitrOS-9 disk with ToolShed's os9: the five
      tools and devsys's native was and wlink in /dd/CMDS, c3's headers in
      /dd/C3/defs, the libraries in /dd/C3/lib, and the MC6839 module in
      /dd/Modules/FPO9 (nfp09's ROM/Float09.bin).

DIR defaults to c3/wdev/out. See README.md for what each step found."""
import argparse
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
C3 = os.path.dirname(HERE)
HOST = os.path.join(C3, "build", "unix")
TOOLS = {"exec": "c3", "prep": "c3prep", "comp1": "c3comp1", "comp2": "c3comp2",
         "optx": "c3optx"}
ENV = dict(os.environ)
ENV.pop("LD_PRELOAD", None)


def run(cmd, **kw):
    return subprocess.run(cmd, env=ENV, capture_output=True, **kw)


def die(msg):
    sys.exit(f"c3wdev: {msg}")


def libs(a):
    src = os.path.join(C3, ".rma")
    mk = os.path.join(src, "mklibs")
    if not os.path.exists(mk):
        die(f"no {mk}: run 'make rma' in {C3} first")
    lib = os.path.join(a.out, "lib")
    work = os.path.join(a.out, "rma")
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(src, work)
    os.makedirs(lib, exist_ok=True)
    n = 0
    for line in open(mk):
        f = line.split()
        if not f or f[0] in ("*", "chd", "shell", "x", "echo"):
            continue
        if f[0] == "rma":
            r = run([a.was] + f[1:], cwd=work)
            if r.returncode:
                die(f"was failed on {f[1]}:\n" + r.stdout.decode("latin-1")[-600:])
            n += 1
        elif f[0] == "merge":
            path = lambda p: os.path.join(lib, p[len("/dd/c3/lib/"):]) \
                if p.startswith("/dd/c3/lib/") else os.path.join(work, p)
            ins = [path(p) for p in f[1:] if not p.startswith(">")]
            dest = path([p[1:] for p in f[1:] if p.startswith(">")][0])
            data = b"".join(open(p, "rb").read() for p in ins)
            open(dest, "wb").write(data)
        else:
            die(f"mklibs line not understood: {line.strip()}")
    print(f"libs: {n} sources assembled; {lib}:", " ".join(sorted(os.listdir(lib))))


def makevars(path):
    text = open(path).read().replace("\\\n", " ")
    get = lambda k: " ".join(m.group(1) for m in re.finditer(rf"^{k}\s*\+?=\s*(.*)$", text, re.M))
    vp = re.search(r"^vpath %\.c (\S+)", text, re.M).group(1)
    return get("OBJS").split(), vp, get("INCS").split(), get("CPPFLAGS").split()


def tools(a):
    lib = os.path.join(a.out, "lib")
    if not os.path.exists(os.path.join(lib, "clib.l")):
        die(f"no {lib}/clib.l: run 'c3wdev.py libs' first")
    defs = os.path.join(C3, ".libc", "include")
    prep, comp, optx = (os.path.join(HOST, d, t) for d, t in
                        (("prep", "c3prep"), ("comp", "c3comp"), ("optx", "c3optx")))
    for t in (prep, comp, optx):
        if not os.path.exists(t):
            die(f"no {t}: run 'make rma' in {C3} first")
    cmds = os.path.join(a.out, "cmds")
    os.makedirs(cmds, exist_ok=True)
    for d, tool in TOOLS.items():
        mk = os.path.join(C3, "build", "os9", d)
        objs, vp, incs, extra = makevars(os.path.join(mk, "makefile"))
        if d == "exec":
            extra = extra + ["-DWDEV"]
        w = os.path.join(a.out, "obj", d)
        os.makedirs(w, exist_ok=True)
        rels = []
        for o in objs:
            base = o[:-2]
            src = os.path.normpath(os.path.join(mk, vp, base + ".c"))
            inc = ["-v=" + os.path.normpath(os.path.join(mk, i[3:])) for i in incs]
            p = run([prep, "-DOS9", "-v=" + defs] + inc + extra + [src])
            c = run([comp], input=p.stdout)
            x = run([optx], input=c.stdout)
            if p.returncode or c.returncode or x.returncode or not x.stdout:
                die(f"{tool}: c3 failed on {base}.c:\n"
                    + (p.stderr + c.stderr + x.stderr).decode("latin-1")[-400:])
            open(os.path.join(w, base + ".a"), "wb").write(x.stdout)
            r = run([a.was, base + ".a", "-o=" + base + ".r"], cwd=w)
            if r.returncode:
                die(f"{tool}: was failed on {base}.a:\n" + r.stdout.decode("latin-1")[-400:])
            rels.append(base + ".r")
        # -M=32: 8K more data (c3prep's stack overflows without it).
        # fp.l before clib.l: the compiler converts floating-point constants
        # with the MC6839, so it needs the real _fpinit, not fpdummy's.
        out = os.path.join(cmds, tool)
        r = run([a.wlink, "-o=" + out, "-n=" + tool, "-M=32", os.path.join(lib, "cstart.r")]
                + rels + ["-l=" + os.path.join(lib, l) for l in ("fp.l", "clib.l", "sys.l")],
                cwd=w)
        if r.returncode:
            die(f"{tool}: wlink failed:\n" + (r.stdout + r.stderr).decode("latin-1")[-600:])
        print(f"tools: {tool}: {len(rels)} objects, {os.path.getsize(out)} bytes")


def disk(a):
    cmds, lib = os.path.join(a.out, "cmds"), os.path.join(a.out, "lib")
    nb = os.path.join(a.devsys, "native", "bin")
    for f in [os.path.join(cmds, t) for t in TOOLS.values()] + \
             [os.path.join(nb, "was"), os.path.join(nb, "wlink")]:
        if not os.path.exists(f):
            die(f"no {f}: run the 'tools' step, and 'make' in devsys")
    d = a.dsk

    def os9(*args, check=True):
        r = run(["os9"] + list(args))
        if check and r.returncode:
            die("os9 " + " ".join(args) + ":\n" + (r.stdout + r.stderr).decode("latin-1"))

    def put(src, dst, text=False):
        os9("copy", "-r", *(["-l"] if text else []), src, f"{d},{dst}")

    for t in list(TOOLS.values()):
        put(os.path.join(cmds, t), f"CMDS/{t}")
    for t in ("was", "wlink"):
        put(os.path.join(nb, t), f"CMDS/{t}")
    for t in list(TOOLS.values()) + ["was", "wlink"]:
        os9("attr", "-q", "-pe", "-npw", "-pr", "-e", "-w", "-r", f"{d},CMDS/{t}")
    for sub in ("C3", "C3/defs", "C3/lib", "Modules"):
        os9("makdir", f"{d},{sub}", check=False)
    defs = os.path.join(C3, ".libc", "include")
    for root, dirs, files in os.walk(defs):
        rel = os.path.relpath(root, defs)
        target = "C3/defs" if rel == "." else "C3/defs/" + rel
        if rel != ".":
            os9("makdir", f"{d},{target}", check=False)
        for f in files:
            put(os.path.join(root, f), f"{target}/{f}", text=True)
    for f in os.listdir(lib):
        put(os.path.join(lib, f), f"C3/lib/{f}")
    if a.fpo9:
        put(a.fpo9, "Modules/FPO9")
    print(f"disk: {d}: CMDS c3 c3prep c3comp1 c3comp2 c3optx was wlink, C3/defs, C3/lib"
          + (", Modules/FPO9" if a.fpo9 else " (no FPO9: floating-point constants won't compile)"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    sub = ap.add_subparsers(dest="step", required=True)
    p = sub.add_parser("libs")
    p.add_argument("--was", required=True)
    p = sub.add_parser("tools")
    p.add_argument("--was", required=True)
    p.add_argument("--wlink", required=True)
    p = sub.add_parser("disk")
    p.add_argument("dsk")
    p.add_argument("--devsys", required=True)
    p.add_argument("--fpo9")
    a = ap.parse_args()
    a.out = os.path.abspath(a.out)
    for k in ("was", "wlink"):
        if getattr(a, k, None):
            setattr(a, k, os.path.abspath(os.path.expanduser(getattr(a, k))))
    {"libs": libs, "tools": tools, "disk": disk}[a.step](a)


if __name__ == "__main__":
    main()
