"""Synthetic native grep checks. Print counts only."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile


def check(exe, root):
    def run(args, **kwargs):
        return subprocess.run([exe, *args], cwd=root, timeout=15, capture_output=True, **kwargs)

    def expect(ok, label):
        if not ok:
            raise SystemExit(label)

    offsets = 0
    subject = root / 'input file'
    patterns = root / 'patterns'
    for options in [[], ['-x'], ['-o'], ['-c'], ['-n'], ['-A1'], ['-b']]:
        for ending in [b'', b'\n', b'\r\n']:
            for size in [0, 2, 65535, 65536, 65537, 131072]:
                head = b'skip\n'
                body = b'a' * size + b'\nq' + ending
                after = b'next\r\n' if ending else b''
                subject.write_bytes(head + body + after)
                with subject.open('rb', buffering=0) as source:
                    source.seek(len(head))
                    r = run(['-m1', *options, 'q'], stdin=source)
                    expect(r.returncode == 0 and not r.stderr, 'Expected one selected line')
                    expect(source.tell() == len(head + body), 'Unexpected shared offset')
                    with subject.open('ab') as output:
                        output.write(b'XYZ')
                    expect(source.read() == after + b'XYZ', 'Read after append')
                offsets += 1
    print('Shared offsets and appended bytes passed:', offsets, flush=True)

    checks = 0
    for matcher in ['-F', '-E', '-G']:
        for separator in [b'\n', b'\r\n']:
            for last in [b'', separator]:
                for via_stdin in [False, True]:
                    value = separator.join([b'red', b'', b'blue']) + last
                    data = b'blue\r\ngreen\r\n\r\nred\r\n'
                    patterns.write_bytes(value)
                    subject.write_bytes(data)
                    args = ['-', subject.name] if via_stdin else [patterns.name]
                    r = run([matcher, '-x', '-f', *args], input=value if via_stdin else data)
                    expect((r.returncode, r.stdout, r.stderr) == (0, b'blue\n\nred\n', b''),
                           'Pattern line ending check')
                    checks += 1
    patterns.write_bytes(b'red\r\n')
    r = run(['-UFxf', patterns.name], input=b'red\nred\r\n')
    expect((r.returncode, r.stdout, r.stderr) == (0, b'red\r\n', b''), 'Binary mode')
    print('Pattern files and binary control passed:', checks + 1)


if __name__ == '__main__':
    if sys.platform != 'win32' or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted':
        raise SystemExit('Hosted Windows only')
    if os.getenv('GITHUB_EVENT_NAME') != 'workflow_dispatch':
        raise SystemExit('Manual runs only')
    with tempfile.TemporaryDirectory() as work:
        check(Path(sys.argv[1]).resolve(strict=True), Path(work))
