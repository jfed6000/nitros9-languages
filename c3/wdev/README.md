# c3 on NitrOS-9 with wdev's `was` and `wlink`

An experiment: c3's OS-9 tools built and run with wdev's assembler and
linker in place of RMA and rlink. `was` and `wlink` take RMA's and rlink's
command lines and read and write the same ROF, so c3's driver only needs
their names (`exec/c3.c`, under `-DWDEV`). The results and how they compare
with wcc are in the shared report.

What this showed on the F256 (Wildbits MAME):

- c3's OS-9 tools as `make os9` builds them (lwtools, `crt0`) don't run:
  `c3comp1` writes from address 0 and jumps to 0.
- The same sources built here, with `was`, `wlink` and Microware-style
  `cstart`, do run, and each tool is smaller. `hello` and `ctest` compile and
  run correctly.
- Linking needs `-M=32` (8K more data; `c3prep`'s stack overflows without
  it) and `fp.l` before `clib.l`: the compiler converts floating-point
  constants with the MC6839, so with `fpdummy` it jumps through a null
  pointer on `5.0`. `FPO9` must therefore be installed even to compile.
- Open: in `ftest`, double add and divide report `BAD`; `c3comp1` runs out
  of memory on larger files (line 123 of `exec/c3.c`; most CoCoC and wdev
  sources of 400 lines or more, often still in their headers).

## What you need

- **wdev** (devsys): `git clone https://github.com/jfed6000/devsys.git`, then
  `make` in it. That builds the Linux `was` (`was/build/unix/was`) and
  `wlink` (`wlink/wlink`), and the F256 ones (`native/bin/was`,
  `native/bin/wlink`). It needs only make, a C compiler and the shell.
- **c3's host tools and library export**: `make rma` in `c3/` (with
  `NITROS9DIR` set as for any nitros9-languages build). That builds c3's
  host compiler and runtime, and nitros9-c-libs as RMA source in `c3/.rma`.
- **ToolShed's `os9`** on the PATH, for the disk step.
- **`FPO9`**: `ROM/Float09.bin` from Mark Murray's nfp09.
- **A copy** of a NitrOS-9 Level 2 boot disk for your machine (the F256
  disks from NitrOS-9 `main` have been tested).

## Steps

```sh
D=~/devsys                              # your devsys clone, after make
python3 c3/wdev/c3wdev.py libs  --was $D/was/build/unix/was
python3 c3/wdev/c3wdev.py tools --was $D/was/build/unix/was --wlink $D/wlink/wlink
cp boot.dsk test.dsk
python3 c3/wdev/c3wdev.py disk test.dsk --devsys $D --fpo9 ~/nfp09/ROM/Float09.bin
```

- `libs` assembles `c3/.rma` with `was` as c3's on-target `mklibs` does with
  `rma`, and merges the libraries (`merge` is concatenation) into
  `c3/wdev/out/lib`.
- `tools` compiles c3's five OS-9 tools (`c3`, `c3prep`, `c3comp1`,
  `c3comp2`, `c3optx`) with c3's host compiler, assembles them with `was`
  and links them with `wlink` into `c3/wdev/out/cmds`.
- `disk` puts the tools and devsys's F256 `was` and `wlink` in `/dd/CMDS`,
  c3's headers in `/dd/C3/defs`, the libraries in `/dd/C3/lib` and `FPO9`
  in `/dd/Modules`.

Then, on the machine:

```
c3 hello.c -f=hello
hello
```

For c3's own tests (`c3/lwbackend/tests`), `putstr.s` uses lwasm's
`export`, which `was` doesn't have yet: delete that line and assemble with
`was putstr.as --pragma=export -o=putstr.r`, then
`c3 ctest.c putstr.r -f=ctest`. Floating-point programs link with
`-l=/dd/C3/lib/clibf.l -l=/dd/C3/lib/fp.l`.

Each `libs` run gives the same libraries apart from the assembly date in
each ROF header; `tools` gives the same modules byte for byte.
