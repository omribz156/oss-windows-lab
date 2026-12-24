"""Exercise #17718 with Microsoft's pinned ls. Supply names without account changes."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile
import unicodedata


source = Path('src/uu/ls/src/display.rs')
names = ['x', 'staff', 'なし', 'José', '文書', 'e\u0301cole', 'ABC', 'Δημήτρης', 'مكتب',
         'グループ', 'ｶﾅ', 'ｂｃ', 'A店e\u0301', '조합', '测试a']
options = ['-l', '-lg', '-lo', '-ln', '-lh', '-l --author', '-ln --author', '-lg --author',
           '-lo --author', '-lG', '-lZ', '-ls', '-li', '-lihs', '-l --color=never']


def require(condition, description):
    if not condition:
        raise SystemExit(description)


def git(*args, data=None):
    return subprocess.run(['git', *args], check=True, input=data, capture_output=True).stdout


def prepare(change):
    require(git('rev-parse', 'HEAD').strip() == b'1c5cd93cc1b2f59d44fb08c6161d9776a874449c', 'Wrong fork')
    original = '1b41df0a1c826f24c7ef671f599da67ed9270f74db9cae0b13617a1fd7a96bcf'
    control = '10f6c28c47cda2279e10e874f8d4605ab65b6be6219a4d2ea84677f607adb5da'
    revised = '9df6108ba5dada7bb46f220cb34cca3ed8161f52b156ca80dba243a4d9c0c083'
    require(hashlib.sha256(source.read_bytes()).hexdigest() == (control if change else original),
            'Unexpected file contents before test')
    if change:
        git('restore', '--source=HEAD', '--worktree', '--', str(source))
    if change:
        diff = git('diff', '--no-color', '--abbrev=7', '3a5ae1319b862e78d7b77cfcceb2276341be9b9d',
                   '9994963ef614ac1d5cde89725cbc4a740a9ff6b4')
        require(hashlib.sha256(diff).hexdigest() == '6c092383176525dbe91770f8e9e1d4f9061decdecf45f08c1516b35e6c5d1497',
                'Unexpected upstream diff')
        # Keep the three production hunks, adapt the two account cache calls.
        diff = diff.split(b'@@ -1454,')[0]
        for func, cache in [(b'display_uname', b'uid_cache'), (b'display_group', b'gid_cache')]:
            before = func + b'(md, config, &mut state.' + cache + b')'
            require(diff.count(before) == 2, 'Unexpected function call')
            diff = diff.replace(before, func + b'(entry, md, config, &mut state.owner_group_caches)')
        git('apply', '--check', '-', data=diff)
        git('apply', '-', data=diff)
    text = source.read_text(encoding='utf-8')
    for field, slot in [('owner_sid', '1..3'), ('group_sid', '4..6')]:
        call = 'sid_cache(config, caches, &item.owner_group().' + field + ')'
        require(text.count(call) == 1, 'Missing account lookup')
        fixture = '''let _ = caches;
    let key = item.file_name().to_str().unwrap();
    let index = key[SLOT].parse::<usize>().unwrap();
    if config.long.numeric_uid_gid { return "6000"; }
    const NAMES: &[&str] = &VALUES;
    NAMES[index]'''.replace('SLOT', slot).replace('VALUES', json.dumps(names, ensure_ascii=False))
        text = text.replace(call, fixture)
    source.write_bytes(text.encode('utf-8'))
    git('diff', '--check')
    require(hashlib.sha256(source.read_bytes()).hexdigest() == (revised if change else control),
            'Unexpected file contents after test')
    print('Checked formatter and synthetic lookup')


def cells(text):
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in 'WF' else 1
               for c in text)


def measure(exe, root, expected):
    files = {f'r{i:02d}-{j:02d}': (a, b) for i, a in enumerate(names) for j, b in enumerate(names)}
    for name in files:
        (root / name).touch()
    passed = 0
    for opt in options:
        result = subprocess.run([exe, *opt.split(), '--time-style=+STAMP', '-d', '--', *files],
                                cwd=root, capture_output=True, timeout=30)
        require(result.returncode == 0 and not result.stderr, 'ls failed for ' + opt)
        rows = result.stdout.decode('utf-8').splitlines()
        require(len(rows) == len(files), 'Wrong number of rows')
        positions = set()
        seen = set()
        for row in rows:
            left, delimiter, name = row.partition('STAMP ')
            require(delimiter and name in files, 'Unexpected file or date')
            seen.add(name)
            owner, group = files[name]
            if opt.startswith('-ln'):
                require(left.split().count('6000') >= 2, 'Unexpected numeric columns')
            else:
                if not opt.startswith('-lg'):
                    require(owner in left.split(), 'Unexpected owner')
                if not opt.startswith(('-lG', '-lo')):
                    require(group in left.split(), 'Unexpected group')
            positions.add(cells(left))
        require(seen == files.keys(), 'Missing file')
        if opt == '-l':
            print('Timestamp columns in long output:', len(positions))
        passed += len(positions) == 1
    print('Aligned formats:', passed, 'of', len(options), 'rows:', len(files) * len(options))
    require(passed == expected, 'Unexpected alignment count')


if __name__ == '__main__':
    action, build = sys.argv[1:3]
    require(build in ['base', 'patch'], 'Choose base or patch')
    if action == 'prepare':
        prepare(build == 'patch')
    elif action == 'measure':
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(sys.argv[3]).resolve(strict=True), Path(tmp), 15 if build == 'patch' else 2)
    else:
        raise SystemExit('Unknown action')
