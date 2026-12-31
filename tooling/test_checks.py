"""Self-check for check_clauses.py, check_includes.py, find_copies.py,
check_docs.py, ratchet.py, image_diff.py and check.sh on throwaway repos. Run: python tooling/test_checks.py"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def run(script, *args):
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, script), *args], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def write(root, rel, text):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)


with tempfile.TemporaryDirectory() as tmp:
    a = os.path.join(tmp, "repoA")
    b = os.path.join(tmp, "repoB")
    os.makedirs(os.path.join(a, ".git"))
    write(a, "docs/features/S5-x.md", "- **S5.1** one\n- **S5.2** two\n- **S5.10** ten\n")
    write(a, "tests/unit/t/main.c", "ZTEST(x, test_s5_01_a) {}\nZTEST(x, test_s5_100_z) {}\n")
    write(a, "src/state/sm.c", '#include "codec.h"\n#include "../led/led.h"\n#include "fs_internal.h"\n'
          '/* #include "main.h" */\n#if 0\n#include "main.h"\n#endif\n')
    write(a, "src/data/codec.h", "")
    write(a, "src/led/led.h", "")
    write(a, "src/fs/fs_internal.h", "")
    write(a, "src/fs/fs.c", '#include "fs_internal.h"\n')
    write(a, "src/main.h", "")
    write(a, "src/main.c", '#include "main.h"\n')
    write(a, "src/x/x.c", '#include "dup.h"\n#include "mine.h"\n')
    write(a, "src/x/mine.h", "")
    write(a, "src/y/mine.h", "")
    write(a, "src/y/dup.h", "")
    write(a, "src/z/dup.h", "")
    write(a, "src/z/z.c", '#include "main.h"\n')
    write(a, "rules.txt", "state !-> data\n* !-> main\n")
    write(b, "src/data/codec.h", "")
    same = "".join(f"line {i}\n" for i in range(50))
    write(a, "src/data/queue.c", same)
    write(b, "src/data/queue.c", same.replace("line 3\n", "line three\n"))
    write(b, "src/other/thing.c", "".join(f"x {i}\n" for i in range(50)))
    write(a, "src/other/thing.c", "".join(f"y {i}\n" for i in range(50)))

    rc, out = run("check_clauses.py", os.path.join(a, "docs/features/S5-x.md"), "--strict")
    assert rc == 1 and "S5.2     GAP" in out and "S5.1     tests" in out, out
    assert "S5.10    GAP" in out, "s5_100 must not count as S5.10: " + out
    assert "1/3 clauses covered" in out, out

    rc, out = run("check_includes.py", a, "--rules", os.path.join(a, "rules.txt"), "--strict")
    assert rc == 1, out
    body = out.split("\n\n")[0]
    assert "state -> data" in body and "private header" in body, out
    assert "led" not in body, "../led/led.h is allowed: " + out
    assert "sm.c:4" not in body and "sm.c:6" not in body, "commented and #if 0 includes must be ignored: " + out
    assert "z -> main" in body, "* !-> main must fire for z.c: " + out
    assert "x.c:1" in body and "ambiguous" in body, out
    assert "x.c:2" not in body, "mine.h in the including dir wins over the other module: " + out
    assert "4 include violations" in out, out
    rc, out = run("check_includes.py", a, "--rules", os.path.join(a, "rules.txt"))
    assert rc == 0, "without --strict the check is advisory"

    rc, out = run("find_copies.py", a, b, "--min", "0.9", "--strict")
    assert rc == 1 and "queue.c" in out and "thing.c" not in out and "1 near-identical pairs" in out, out
    rc, out = run("find_copies.py", a, b, "--min", "0.999")
    assert rc == 0 and "0 near-identical pairs" in out, out

    c = os.path.join(tmp, "repoC")
    write(c, "Kconfig", "config FOO\n\tbool \"foo\"\nmodule = BAR\n")
    write(c, "src/foo.c", "int foo_init(void) { return CONFIG_VERSION_UNKNOWN + EVT_CONFIG_CHANGED; }\n")
    write(c, "docs/enum.md", "posts CONFIG_CHANGED\n")
    write(c, "docs/legacy.md", "`src/old.c`\n")
    write(c, "docs/b.md", "`workspace/x/` `src/b_gone.c`\n")
    write(c, "rules.txt", "# comment\ndocs/legacy.md  # other codebase\ndocs/b.md workspace/x/\n")
    write(c, "docs/a.md", "CONFIG_FOO, CONFIG_GONE, CONFIG_BAR_LOG_LEVEL_DBG, CONFIG_VERSION_UNKNOWN\n"
          "`src/foo.c` `src/gone.c` `src/` `tracker/gps_int` `foo_init()` `gone_init()`\n"
          "```\n`src/fenced.c`\n```\n")
    write(c, "docs/field-tests/old.md", "`src/gone.c` CONFIG_GONE\n")
    subprocess.run(["git", "init", "-q", c], check=True)
    subprocess.run(["git", "-C", c, "add", "."], check=True)
    rc, out = run("check_docs.py", c, "--ncs", tmp, "--also", c, "--rules", os.path.join(c, "rules.txt"), "--strict")
    assert rc == 1, out
    assert "a.md:1: kconfig CONFIG_GONE" in out and "path src/gone.c" in out and "gone_init()" in out, out
    assert "field-tests" not in out and "fenced" not in out and "gps_int" not in out, out
    assert "CONFIG_CHANGED" not in out, "an enum tail is not Kconfig: " + out
    assert "legacy.md" not in out and "workspace/x/" not in out and "b.md:1: path src/b_gone.c" in out, out
    assert "4 doc drift findings" in out and "2 rules" in out, out

    rt = os.path.join(tmp, "ratchet.txt")
    with open(rt, "w", encoding="utf-8") as fh:
        fh.write("# note\ncore includes 2\n")
    assert run("ratchet.py", "core", "includes", "2", "--file", rt) == (0, "")
    rc, out = run("ratchet.py", "core", "includes", "3", "--file", rt)
    assert rc == 1 and "allowed 2" in out, out
    rc, out = run("ratchet.py", "core", "includes", "1", "--file", rt)
    assert rc == 0 and "Lower the number" in out, out
    assert run("ratchet.py", "other", "includes", "0", "--file", rt) == (0, "")
    assert run("ratchet.py", "other", "includes", "1", "--file", rt)[0] == 1

    def build(name, code, config, dts="/ { a; };\n", bss=64):
        """A west build folder with one image "app": a tiny ELF32 with text, data and bss."""
        import struct
        z = os.path.join(tmp, name, "app", "zephyr")
        data = b"\x01" * 8
        secs = [(0, 0, 0, b""), (1, 6, 0x34, code), (1, 3, 0x34 + len(code), data), (8, 3, 0, b"")]
        blob = code + data
        shoff = 0x34 + len(blob)
        head = b"\x7fELF\x01\x01\x01" + bytes(9) + struct.pack("<HHIIIIIHHHHHH", 2, 40, 1, 0, 0, shoff, 0, 0x34, 0, 0, 40, len(secs), 0)
        table = b"".join(struct.pack("<IIIIIIIIII", 0, kind, flags, 0, off, bss if kind == 8 else len(body), 0, 0, 1, 0)
                         for kind, flags, off, body in secs)
        os.makedirs(z)
        with open(os.path.join(z, "zephyr.elf"), "wb") as fh:
            fh.write(head + blob + table)
        write(tmp, os.path.join(name, "app", "zephyr", ".config"), config)
        write(tmp, os.path.join(name, "app", "zephyr", "zephyr.dts"), dts)
        write(tmp, os.path.join(name, "zephyr", ".config"), "CONFIG_SYSBUILD=y\n")
        return os.path.join(tmp, name)

    one = build("b1", b"\xaa" * 16, "CONFIG_A=y\n# CONFIG_B is not set\n")
    same = build("b2", b"\xaa" * 16, "CONFIG_A=y\n# CONFIG_B is not set\n")
    other = build("b3", b"\xbb" * 20, "CONFIG_A=y\nCONFIG_B=y\nCONFIG_C=5\n", dts="/ { b; };\n", bss=128)
    rc, out = run("image_diff.py", one, same, "--same")
    assert rc == 0 and "same image: yes" in out and "code   identical" in out, out
    rc, out = run("image_diff.py", one, other, "--same")
    assert rc == 1 and "same image: NO" in out, out
    assert "24 ->        28 bytes (+4)" in out and "72 ->       136 bytes (+64)" in out, out
    assert "CONFIG_B: n -> y" in out and "CONFIG_C: absent -> 5" in out and "devicetree: 2 line(s) differ" in out, out
    rc, out = run("image_diff.py", one, other, "--json")
    assert rc == 0 and '"code_same": false' in out, out

    def gate(cwd, *args):
        env = dict(os.environ, NRFMODULE_TOOLING=HERE, GIT_CEILING_DIRECTORIES=tmp)
        r = subprocess.run(["bash", os.path.join(HERE, "check.sh"), *args], cwd=cwd, env=env, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def commit(repo, rel, text):
        write(repo, rel, text)
        subprocess.run(["git", "-C", repo, "add", "."], check=True)
        subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                        "-c", "core.hooksPath=/dev/null", "commit", "-qm", rel], check=True)

    g = os.path.join(tmp, "repoG")
    subprocess.run(["git", "init", "-q", g], check=True)
    commit(g, "docs/a.md", "a\n")
    commit(g, "docs/b.md", "b\n")
    commit(g, "ok.c", "int ok(void)\n{\n\treturn 0;\n}\n")
    commit(g, "bad.c", "#ifdef CONFIG_X\nint x;\n#endif\n")
    for bad in ("nope..HEAD", "HEAD.." + "1" * 40, "docs"):
        rc, out = gate(g, "--range", bad)
        assert rc == 2 and "check.sh: git could not read range '%s'" % bad in out and "no C/C++ files" not in out, out
    assert gate(g, "--range", "HEAD~3..HEAD~2") == (0, "check: no C/C++ files to check.\n")
    rc, out = gate(g, "--range", "HEAD~2..HEAD~1")
    assert rc == 0 and "check: 1 file(s)" in out and "check: OK" in out, out
    rc, out = gate(g, "--range", "HEAD~2..HEAD")
    assert rc == 1 and "check: 2 file(s)" in out and "check: FAILED" in out, out
    assert gate(g) == (0, "check: no C/C++ files to check.\n")
    rc, out = gate(g, "--all")
    assert rc == 1 and "check: 2 file(s)" in out, out
    for args in (("--range",), ("--range", ""), ("--range", "--stat"), ("--range", "--cached")):
        rc, out = gate(g, *args)
        assert rc == 2 and "--range needs" in out, out
    dash = "int d; /* a " + chr(0x2014) + " b */\n"
    write(g, "dash.c", dash)
    subprocess.run(["git", "-C", g, "add", "."], check=True)
    rc, out = gate(g)
    assert rc == 1 and "check: 1 file(s)" in out, out
    commit(g, "dash.c", dash)
    blob = subprocess.run(["git", "-C", g, "rev-parse", "HEAD:dash.c"], capture_output=True, text=True, check=True).stdout.strip()
    rc, out = gate(g, "--range", "HEAD~1..HEAD")
    assert rc == 1, out
    blob_file = os.path.join(g, ".git", "objects", blob[:2], blob[2:])
    os.chmod(blob_file, 0o600)  # git objects are read-only, Windows refuses to delete those
    os.remove(blob_file)
    rc, out = gate(g, "--range", "HEAD~1..HEAD")
    assert rc == 2 and "could not read the diff of range 'HEAD~1..HEAD'" in out, out
    write(g, ".git/index", "broken")
    for args in ((), ("--all",)):
        rc, out = gate(g, *args)
        assert rc == 2 and "check.sh: git could not read" in out, out
    plain = os.path.join(tmp, "plain")
    os.makedirs(plain)
    for args, what in (((), "the staged files"), (("--all",), "the tracked files"), (("--range", "a..b"), "range 'a..b'")):
        rc, out = gate(plain, *args)
        assert rc == 2 and "check.sh: git could not read " + what in out, out

print("test_checks: ok")
