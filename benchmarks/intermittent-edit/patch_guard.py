"""Replay only the checked-in synthetic patch against a disposable Git repository."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory

FIXTURE = Path(__file__).resolve().parent / 'fixture'
PATCH = (FIXTURE / 'expected.diff').read_bytes()


def git(repo, *args, data=None, raw=False):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    command = ['git', '-c', 'user.name=Local Example', '-c', 'user.email=example@example.test',
               '-c', 'core.hooksPath=' + os.devnull, *args]
    output = subprocess.run(command, cwd=repo, env=env, input=data, capture_output=True,
                            check=True, timeout=15).stdout
    return output if raw else output.strip()


@dataclass(frozen=True)
class Record:
    base: bytes
    patch: bytes
    files: tuple


def fingerprint(repo):
    return tuple(hashlib.sha256((repo / name).read_bytes()).digest()
                 for name in ['shipping.py', 'check.py', 'dependencies.lock'])


@contextmanager
def example():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / 'source'
        source.mkdir()
        git(source, 'init', '-q')
        for name in ['shipping.py', 'check.py']:
            copyfile(FIXTURE / name, source / name)
        (source / 'dependencies.lock').write_text('fixture=1\n')
        git(source, 'add', '.')
        git(source, 'commit', '-qm', 'baseline')
        record = Record(git(source, 'rev-parse', 'HEAD'), hashlib.sha256(PATCH).digest(),
                        fingerprint(source))
        (source / 'dependencies.lock').write_text('fixture=2\n')
        git(source, 'commit', '-qam', 'new dependencies')
        for name in ['current', 'restored']:
            git(root, 'clone', '--local', '--quiet', 'source', name)
        git(root / 'restored', 'checkout', '-q', '--detach', record.base.decode())
        yield root / 'current', root / 'restored', record


def restore(repo, record, patch):
    if git(repo, 'rev-parse', 'HEAD') != record.base:
        raise ValueError('wrong commit')
    if fingerprint(repo) != record.files or git(repo, 'status', '--porcelain'):
        raise ValueError('workspace changed')
    if hashlib.sha256(patch).digest() != record.patch or patch != PATCH:
        raise ValueError('patch changed')
    git(repo, 'apply', '--check', '-', data=patch)
    git(repo, 'apply', '-', data=patch)
    if git(repo, 'diff', '--name-only') != b'shipping.py':
        raise AssertionError('unexpected path')
    result = subprocess.run([sys.executable, '-E', '-s', '-S', '-B', 'check.py'],
                            cwd=repo, capture_output=True, timeout=10, check=True)
    if result.stdout.strip() != b'3 cases passed':
        raise AssertionError('test output changed')


def replay():
    with example() as (current, restored, record):
        git(current, 'apply', '--check', '-', data=PATCH)
        try:
            restore(current, record, PATCH)
        except ValueError as error:
            if str(error) != 'wrong commit':
                raise
        else:
            raise AssertionError('accepted changed base')
        restore(restored, record, PATCH)
        print('PASS: cleanly applicable patch rejected on new HEAD, 3 cases passed at saved base')


if __name__ == '__main__':
    replay()
