"""Keep a disconnected draft separate. Only publish a reviewed, exact local move."""
from dataclasses import dataclass
from hashlib import sha256
import subprocess
import sys

from branches import BASE, DRAFT, NAME, NEW_RATE, REF, attempts, clone, git, head, require

DEST = "fees.py"


def changes(repo, old, new):
    # Paths are NUL terminated. A rename has both a source and a destination.
    fields = git(repo, "diff", "--name-status", "-z", "--find-renames=100%",
                 old, new, "--", raw=True)
    return fields.split(b"\0")[:-1]


def file_at(repo, rev, name):
    return git(repo, "show", f"{rev}:{name}", raw=True)


def entries(repo, rev):
    rows = {}
    for item in git(repo, "ls-tree", "-r", "-z", rev, raw=True).split(b"\0")[:-1]:
        metadata, path = item.split(b"\t", 1)
        mode, kind, oid = metadata.split()
        rows[path] = (mode, kind, oid)
    return rows


@dataclass(frozen=True)
class Review:
    base: str
    tip: str
    source: str
    destination: str
    digest: bytes


def propose(repo, saved, draft):
    """A suggestion only. Other histories are held for review without writing any files."""
    data = draft.read_bytes()
    require(sha256(data).digest() == saved.digest and data == DRAFT, "wrong draft")
    tip = head(repo)
    git(repo, "merge-base", "--is-ancestor", saved.base, tip)
    old, new = entries(repo, saved.base), entries(repo, tip)
    src, dst = NAME.encode(), DEST.encode()
    require(file_at(repo, saved.base, NAME) == BASE, "wrong base")
    if src in new:
        raise ValueError("original path occupied")
    matches = [path for path, entry in new.items() if entry == old[src]]
    if len(matches) > 1:
        raise ValueError("ambiguous copies")
    require(matches == [dst] and old[src][:2] == (b"100644", b"blob"),
            "deleted, modified or unexpected destination")
    require(changes(repo, saved.base, tip) == [b"R100", src, dst], "review other changes")
    return Review(saved.base, tip, NAME, DEST, saved.digest)


def publish(root, target, saved, draft, approved, *, before_update=None):
    # A fixture-specific trusted publisher rechecks everything the reviewer saw.
    require(approved is not None, "review required")
    require(approved == propose(target, saved, draft), "stale approval")
    candidate = clone(root, target, "candidate")
    require(head(candidate) == approved.tip, "target advanced")
    path = candidate / DEST
    require(not path.is_symlink() and path.read_bytes() == BASE, "unexpected file")
    # Use only the exact synthetic bytes validated above, never an untrusted checkout.
    path.write_bytes(DRAFT)
    git(candidate, "add", "--", DEST)
    git(candidate, "commit", "-qm", "apply reviewed fee at its new path")
    tested = head(candidate)
    require(changes(candidate, approved.tip, tested) == [b"M", DEST.encode()], "unexpected diff")
    check = clone(root, candidate, "check")
    require(head(check) == tested and not git(check, "status", "--porcelain"), "dirty check")
    require(entries(check, tested).keys() == {DEST.encode()}, "unexpected path")
    require((check / DEST).read_bytes() == DRAFT, "unexpected content")
    cmd = "import runpy; total=runpy.run_path('fees.py')['total'];print(*(total(i) for i in (0,1,3)))"
    output = subprocess.check_output([sys.executable, "-I", "-B", "-c", cmd], cwd=check, timeout=10)
    require(output.strip() == b"3 13 33", "unexpected totals")
    require(not git(check, "status", "--porcelain"), "test changed checkout")
    git(target, "fetch", "-q", str(candidate), tested)
    if before_update:
        before_update()
    git(target, "update-ref", REF, tested, approved.tip)
    return tested


def edit(other, action):
    old, new = other / NAME, other / DEST
    old.rename(new)
    if action == "delete":
        new.unlink()
    elif action == "replace":
        old.write_bytes(NEW_RATE)
    elif action == "change":
        new.write_bytes(NEW_RATE)
    elif action == "duplicate":
        (other / "copy.py").write_bytes(BASE)
    elif action == "link":
        new.unlink()
        new.symlink_to("elsewhere")
    elif action == "extra":
        (other / "notes").write_text("review separately")
    else:
        require(action == "rename", "unknown action")
    git(other, "add", "-A")
    git(other, "commit", "-qm", action)
    git(other, "push", "-q", "origin", REF)
    return head(other)


def replay():
    with attempts() as (root, repo, _, other, draft, saved):
        tip = edit(other, "rename")
        require(propose(repo, saved, draft) == Review(saved.base, tip, NAME, DEST, saved.digest),
                "unexpected proposal")
        require(head(repo) == tip, "a suggestion changed the branch")
        # Explicit decision for the known invoice fixture. Git similarity is not consent.
        approved = Review(saved.base, tip, NAME, DEST, saved.digest)
        tested = publish(root, repo, saved, draft, approved)
        require(head(repo) == tested and file_at(repo, tested, DEST) == DRAFT, "wrong result")
        require(NAME.encode() not in entries(repo, tested), "old name restored")
        print("PASS approved move invoice.py -> fees.py, totals 3 13 33, old path absent")
    with attempts() as (_, repo, _, other, draft, saved):
        tip = edit(other, "delete")
        try:
            propose(repo, saved, draft)
        except ValueError as exc:
            require("deleted" in str(exc), "unexpected rejection")
        else:
            raise AssertionError("accepted deletion")
        require(head(repo) == tip and not entries(repo, tip), "deleted file restored")
        require(draft.read_bytes() == DRAFT, "draft lost")
        print("PASS deletion respected, draft retained, target unchanged")


if __name__ == "__main__":
    replay()
