"""A real three-way merge and conditional Git ref update in disposable repositories."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from patch_guard import git

REF = "refs/heads/main"
NAME = "invoice.py"
BASE = b'''LABEL = "old"


def label():
    return LABEL


def total(items):
    return items * 10
'''
DRAFT = BASE.replace(b"* 10", b"* 10 + 3")
NEW_RATE = BASE.replace(b"* 10", b"* 12")
NEW_LABEL = BASE.replace(b'"old"', b'"new"')
# Explicit reviewed choice for this one fixture. Never resolve arbitrary code this way.
REVIEWED = NEW_RATE.replace(b"* 12", b"* 12 + 3")


def require(value, why):
    if not value:
        raise ValueError(why)


def head(repo):
    return git(repo, "rev-parse", "HEAD").decode()


def save(repo, data):
    (repo / NAME).write_bytes(data)
    git(repo, "add", NAME)
    git(repo, "commit", "-qm", "fixture edit")
    return head(repo)


def clone(root, source, name):
    git(root, "clone", "--no-local", "-q", str(source), name)
    return root / name


@dataclass(frozen=True)
class Checkpoint:
    base: str
    digest: bytes


@contextmanager
def attempts():
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        seed = root / "seed"
        seed.mkdir()
        git(seed, "init", "-q", "-b", "main")
        base = save(seed, BASE)
        git(root, "clone", "-q", "--bare", "--no-local", str(seed), "target.git")
        target = root / "target.git"
        a, b = clone(root, target, "a"), clone(root, target, "b")
        (a / NAME).write_bytes(DRAFT)
        draft = root / "saved-draft"
        draft.write_bytes((a / NAME).read_bytes())
        checkpoint = Checkpoint(base, sha256(draft.read_bytes()).digest())
        require((b / NAME).read_bytes() == BASE, "edits leaked to B")
        yield root, target, a, b, draft, checkpoint


def merge(root, target, draft, checkpoint):
    require(sha256(draft.read_bytes()).digest() == checkpoint.digest, "draft changed")
    tip = head(target)
    git(target, "merge-base", "--is-ancestor", checkpoint.base, tip)
    original = root / "original"
    incoming = root / "incoming"
    for path, commit in ((original, checkpoint.base), (incoming, tip)):
        path.write_bytes(git(target, "show", f"{commit}:{NAME}", raw=True))
    # -p keeps all inputs untouched. Exit status 1 is one conflicting section.
    try:
        merged = git(root, "merge-file", "-p", str(draft), str(original), str(incoming), raw=True)
    except subprocess.CalledProcessError as exc:
        if exc.returncode != 1 or b"<<<<<<<" not in exc.stdout:
            raise
        return tip, None
    return tip, merged


def verify_and_publish(root, target, tip, content, expected, *, race=False):
    # The only executable inputs are the two reviewed local fixture variants.
    require(content in (REVIEWED, NEW_LABEL.replace(b"* 10", b"* 10 + 3")), "unreviewed")
    candidate = clone(root, target, "candidate")
    require(head(candidate) == tip, "target advanced before review")
    tested = save(candidate, content)
    check = clone(root, candidate, "check")
    require(head(check) == tested and not git(check, "status", "--porcelain"), "dirty checkout")
    program = "import invoice;print(invoice.label(),*(invoice.total(i) for i in (0,1,3)))"
    actual = subprocess.check_output([sys.executable, "-E", "-s", "-B", "-c", program],
                                      cwd=check, timeout=10).decode().strip()
    require(actual == expected, "wrong clean result")
    require(not git(check, "status", "--porcelain"), "test wrote files")
    git(target, "fetch", "-q", str(candidate), tested)
    if race:
        other = clone(root, target, "other")
        save(other, NEW_LABEL)
        git(other, "push", "-q", "origin", REF)
    # Only the bare local target is updated. Git checks the old object under the lock.
    git(target, "update-ref", REF, tested, tip)
    require(head(target) == tested, "wrong revision")
    return actual


def replay(conflict=True):
    with attempts() as (root, target, a, b, draft, checkpoint):
        later = save(b, NEW_RATE if conflict else NEW_LABEL)
        git(b, "push", "-q", "origin", REF)
        require(head(target) != checkpoint.base, "missing intervening change")
        tip, proposal = merge(root, target, draft, checkpoint)
        require(tip == later and (proposal is None) == conflict, "wrong merge decision")
        require(head(target) == later and draft.read_bytes() == (a / NAME).read_bytes() == DRAFT,
                "saved work changed")
        if conflict:
            proposal = REVIEWED
        output = verify_and_publish(root, target, tip, proposal,
                                    "old 3 15 39" if conflict else "new 3 13 33")
        require((b / NAME).read_bytes() == (NEW_RATE if conflict else NEW_LABEL),
                "published into agent B's working tree")
        return output


if __name__ == "__main__":
    print("PASS conflict reviewed:", replay())
    print("PASS separate edits merged:", replay(False))
