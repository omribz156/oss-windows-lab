"""Compare synthetic command lines. Invoke executables directly, without a shell."""
import ctypes
import itertools
import json
import platform
import struct
import subprocess
import sys
import tempfile
from pathlib import Path


def check(ok, name):
    if not ok:
        raise SystemExit("Check failed: " + name)


def shell_words(tail):
    parse = ctypes.windll.shell32.CommandLineToArgvW
    parse.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int)]
    parse.restype = ctypes.POINTER(ctypes.c_wchar_p)
    release = ctypes.windll.kernel32.LocalFree
    release.argtypes = [ctypes.c_void_p]
    release.restype = ctypes.c_void_p
    n = ctypes.c_int()
    p = parse("example.exe " + tail, ctypes.byref(n))
    check(bool(p), "shell parser")
    try:
        return p[1:n.value]
    finally:
        release(p)


def invoke(exe, prefix, raw, cwd):
    args = subprocess.list2cmdline([str(exe), *prefix]) + " " + raw
    p = subprocess.run(args, executable=str(exe), capture_output=True,
                       cwd=cwd, timeout=15, shell=False)
    check(p.returncode == 0 and not p.stderr, "synthetic process")
    return p.stdout


def cases():
    yield r'"a""a" "a""a" "a""a"'
    yield r'"" " " x ""'
    yield '"x""y"\t""\tlast'
    yield r'"C:\demo folder\\" "📎" "שלום"'
    yield r'"one""two*"'
    for n, inside, pair in itertools.product(range(10), [False, True], [False, True]):
        yield ('"a' if inside else 'a') + ('\\' * n) + ('""' if pair else '"') + 'b c" tail'
    for n in range(1, 13):
        yield '"' * n + ' abc "x y" z'
    for words in [['a"b', 'c d', 'e'], ['a\\"', '', '  '], ['"x"', 'y\\', '"'], ['_', '1', '2']]:
        yield subprocess.list2cmdline(words)


def main():
    mode, path, target = sys.argv[1:]
    exe = Path(path).resolve()
    expected = 0xAA64 if target.startswith("aarch64") else 0x8664
    with exe.open("rb") as f:
        f.seek(60)
        f.seek(struct.unpack("<I", f.read(4))[0] + 4)
        check(struct.unpack("<H", f.read(2))[0] == expected, "executable architecture")
    with tempfile.TemporaryDirectory() as directory:
        def tool(raw):
            return invoke(exe, ["printf", "<%s>"], raw, directory)
        def python_words(raw):
            return json.loads(invoke(sys.executable, ["-I", "-S", str(Path(__file__).resolve()),
                                                      "reference"], raw, directory))
        sample = next(cases())
        corrected = ['a"a'] * 3
        check(python_words(sample) == corrected, "Python argument control")
        observed = invoke(exe, ["printf", "%s-%s-%s"], sample, directory)
        check(observed == (b'a"a aa aa--' if mode == "before" else b'a"a-a"a-a"a'), "three operands")
        print(mode, "three-operand assertion passed", target, platform.python_version())
        print("Shell32 agrees with Python for the issue example:", shell_words(sample) == corrected)
        matches = shell = controls = 0
        for raw in cases():
            words = python_words(raw)
            actual = tool(raw)
            matches += actual == "".join("<" + w + ">" for w in words).encode("utf-8")
            shell += actual == "".join("<" + w + ">" for w in shell_words(raw)).encode("utf-8")
            controls += 1
        print(mode, "matching Python", matches, "matching Shell32", shell, "of", controls)
        if mode == "after":
            check(matches == controls, "argument comparison")
        Path(directory, "letter.txt").write_bytes(b"x")
        check(tool('*.txt') == b"<letter.txt>", "ordinary expansion")
        check(tool('"*.txt"') == b"<*.txt>", "quoted pattern")
        check(tool('"a b" *.txt') == b"<a b><letter.txt>", "mixed glob")
        if mode == "after":
            check(tool('"a""a" *.txt') == b'<a"a><letter.txt>', "glob after doubled quote")
        print(mode, "wildcard controls passed")


if __name__ == "__main__":
    if sys.argv[1] == "reference":
        print(json.dumps(sys.argv[2:]))
    else:
        main()
