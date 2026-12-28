"""Compare two firmware builds: size, code, final Kconfig and final devicetree.

  python tooling/image_diff.py <base build dir> <head build dir> [--json] [--same]

A build dir is a west build folder. Every image in it is compared with the
image of the same name in the other one (sysbuild: the app and mcuboot).
Read per image: zephyr/zephyr.elf, zephyr/.config, zephyr/zephyr.dts.

  flash   bytes of the sections that are loaded and hold data
  ram     bytes of the loaded sections that can be written (data, bss, noinit)
  code    identical when every executable section has the same bytes

--same exits 1 unless code, Kconfig and devicetree are identical in every
image: the proof for a change that must not alter the image (a rename, a
move, a deletion of unused code). Text such as the version banner sits in
read-only data and is not part of the code check.
"""
import argparse
import difflib
import hashlib
import json
import os
import struct
import sys

SHF_WRITE, SHF_ALLOC, SHF_EXEC, SHT_NOBITS = 1, 2, 4, 8
MAX_LINES = 40


def elf_facts(path):
    """flash and ram bytes and a hash of the executable sections of an ELF32 little-endian file."""
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        raise ValueError(f"{path}: not a 32-bit little-endian ELF file")
    shoff, = struct.unpack_from("<I", data, 32)
    shentsize, shnum = struct.unpack_from("<HH", data, 46)
    flash = ram = 0
    code = hashlib.sha256()
    for i in range(shnum):
        _, kind, flags, _, offset, size = struct.unpack_from("<IIIIII", data, shoff + i * shentsize)
        if not flags & SHF_ALLOC:
            continue
        if kind != SHT_NOBITS:
            flash += size
        if flags & SHF_WRITE:
            ram += size
        if flags & SHF_EXEC and kind != SHT_NOBITS:
            code.update(data[offset:offset + size])
    return {"flash": flash, "ram": ram, "code": code.hexdigest()}


def kconfig(path):
    out = {}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if line.startswith("CONFIG_") and "=" in line:
                key, value = line.split("=", 1)
                out[key] = value
            elif line.startswith("# CONFIG_") and line.endswith(" is not set"):
                out[line[2:-len(" is not set")]] = "n"
    return out


def text_diff(base, head):
    with open(base, encoding="utf-8", errors="replace") as a, open(head, encoding="utf-8", errors="replace") as b:
        lines = difflib.unified_diff(a.read().splitlines(), b.read().splitlines(), lineterm="", n=0)
        return [l for l in lines if l[:1] in "+-" and l[:3] not in ("+++", "---")]


def images(build):
    """{image name: its zephyr folder}. A plain build has one image named after the folder."""
    if os.path.isfile(os.path.join(build, "zephyr", "zephyr.elf")):
        return {os.path.basename(os.path.normpath(build)): os.path.join(build, "zephyr")}
    found = {}
    for name in sorted(os.listdir(build)):
        z = os.path.join(build, name, "zephyr")
        if os.path.isfile(os.path.join(z, ".config")) and os.path.isfile(os.path.join(z, "zephyr.elf")):
            found[name] = z
    return found


def compare(base, head):
    a, b = elf_facts(os.path.join(base, "zephyr.elf")), elf_facts(os.path.join(head, "zephyr.elf"))
    ka, kb = kconfig(os.path.join(base, ".config")), kconfig(os.path.join(head, ".config"))
    config = [f"{k}: {ka.get(k, 'absent')} -> {kb.get(k, 'absent')}" for k in sorted(set(ka) | set(kb)) if ka.get(k) != kb.get(k)]
    dts = []
    if all(os.path.isfile(os.path.join(d, "zephyr.dts")) for d in (base, head)):
        dts = text_diff(os.path.join(base, "zephyr.dts"), os.path.join(head, "zephyr.dts"))
    return {"flash": [a["flash"], b["flash"]], "ram": [a["ram"], b["ram"]], "code_same": a["code"] == b["code"],
            "config": config, "devicetree": dts}


def show(name, r):
    print(f"image {name}")
    for key in ("flash", "ram"):
        old, new = r[key]
        print(f"  {key:6} {old:>9,} -> {new:>9,} bytes ({new - old:+,})")
    print(f"  code   {'identical' if r['code_same'] else 'changed'}")
    for key, title in (("config", "Kconfig"), ("devicetree", "devicetree")):
        print(f"  {title}: {len(r[key])} line(s) differ")
        for line in r[key][:MAX_LINES]:
            print(f"    {line}")
        if len(r[key]) > MAX_LINES:
            print(f"    ... {len(r[key]) - MAX_LINES} more")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("base")
    ap.add_argument("head")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--same", action="store_true", help="exit 1 unless code, Kconfig and devicetree are identical")
    args = ap.parse_args()
    a, b = images(args.base), images(args.head)
    common = [n for n in a if n in b]
    if not common:
        sys.exit(f"no image with the same name in both builds: {sorted(a)} and {sorted(b)}")
    result = {n: compare(a[n], b[n]) for n in common}
    only = sorted(set(a) ^ set(b))
    if args.json:
        print(json.dumps({"images": result, "only_in_one": only}, indent=1))
    else:
        for n in common:
            show(n, result[n])
        if only:
            print(f"only in one build: {', '.join(only)}")
    same = not only and all(r["code_same"] and not r["config"] and not r["devicetree"] for r in result.values())
    if args.same:
        print("same image: yes" if same else "same image: NO")
        return 0 if same else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
