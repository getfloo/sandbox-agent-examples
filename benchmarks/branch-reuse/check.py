"""Offline local rehearsal. Use only the generated inputs and trusted test code."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import base64
import io
import json
import os
import shutil
import subprocess
import tarfile
import unittest

PYTHON = "python@sha256:1881c05f01b230414fa4b1fc23f0ac4890a34d1ebdfddbf8e06324dc0bf02ff3"
NODE = "node@sha256:f3690d9da7fcdea20facb2f14f08cbd0f6e442164d8b4bae44f11e850597b48f"
LOCKS = ("requirements.txt", "package.json", "package-lock.json")


def digest(file):
    h = sha256()
    with file.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def tree(folder):
    records = []
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError("link in cache")
        if path.is_file():
            records.append([path.relative_to(folder).as_posix(), digest(path)])
    return sha256(json.dumps(records).encode()).hexdigest()


def docker(image, work, script, mounts=(), args=()):
    opts = ["docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--tmpfs", "/tmp:mode=1777",
            "--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp", "-w", "/work",
            "-v", f"{work}:/work"]
    for path, name in mounts:
        opts.extend(["-v", f"{path}:/{name}:ro"])
    subprocess.run([*opts, image, "sh", "-ec", script, "job", *args], check=True, timeout=90)


def sources(folder, revision):
    # Generate a tiny pure Python wheel and npm tarball instead of fetching packages.
    v = f"{revision}.0.0"
    name = f"toycalc-{v}"
    wheel = folder / f"{name}-py3-none-any.whl"
    info = name + ".dist-info/"
    files = {"toycalc.py": f"VALUE = {revision}\n",
             info+"METADATA": f"Metadata-Version: 2.1\nName: toycalc\nVersion: {v}\n",
             info+"WHEEL": "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"}
    with ZipFile(wheel, "w") as z:
        rows = []
        for path, text in files.items():
            blob = text.encode()
            h = base64.urlsafe_b64encode(sha256(blob).digest()).rstrip(b"=").decode()
            z.writestr(path, blob)
            rows.append(f"{path},sha256={h},{len(blob)}")
        z.writestr(info+"RECORD", "\n".join(rows+[info+"RECORD,,"])+"\n")
    (folder / LOCKS[0]).write_text(f"toycalc=={v} --hash=sha256:{digest(wheel)}\n")
    package = {"name": "toysum", "version": v, "main": "index.js",
               "scripts": {"postinstall": "node -e \"require('fs').writeFileSync('ran','yes')\""}}
    with tarfile.open(folder / "toysum.tgz", "w:gz") as tar:
        for path, text in (("package.json", json.dumps(package)),
                           ("index.js", f"module.exports={revision}")):
            entry = tarfile.TarInfo("package/"+path)
            entry.size = len(text.encode())
            tar.addfile(entry, io.BytesIO(text.encode()))
    (folder / "package.json").write_text(json.dumps({
        "name": "demo", "version": v, "dependencies": {"toysum": "file:toysum.tgz"}}))


def install(cache, tools, revision):
    cache.mkdir()
    sources(cache, revision)
    docker(PYTHON, cache, """
python -m pip --disable-pip-version-check install -q --no-index --no-cache-dir --no-compile \
  --find-links=. --only-binary=:all: --require-hashes --target py -r requirements.txt
""")
    docker(NODE, cache, """
npm install --package-lock-only --ignore-scripts --no-audit --no-fund --offline --silent
npm ci --offline --ignore-scripts --no-audit --no-fund --silent
test ! -e node_modules/toysum/ran
""")
    # A moderate binary makes a same-size change beyond the first block observable.
    with (cache / "vectors.bin").open("wb") as out:
        for _ in range(16):
            out.write(bytes([revision]) * 1024**2)
    if not (tools / "node").exists():
        docker(NODE, tools, "cp /usr/local/bin/node . && chmod 755 node")
    return tree(cache), tree(tools)


def git(folder, *args):
    env = {"PATH": os.environ["PATH"], "HOME": str(folder.parent), "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.check_output(["git", "-c", "user.name=Local Test", "-c",
        "user.email=test@example.invalid", *args], cwd=folder, env=env, text=True).strip()


def preflight(folder, cache, trusted):
    if tree(cache) != trusted[0]:
        raise ValueError("cache changed")
    for name in LOCKS:
        path = folder / name
        if path.is_symlink() or digest(path) != digest(cache / name):
            raise ValueError("changed dependency inputs")


def execute(folder, cache, tools, trusted, i, revision):
    preflight(folder, cache, trusted)
    if tree(tools) != trusted[1]:
        raise ValueError("runtime changed")
    if (folder / "result.txt").exists():
        raise ValueError("stale output")
    docker(PYTHON, folder, """
test ! -e /work/result.txt
test ! -e /work/../job-1/answer.txt
test -z "${NPM_TOKEN:-}${FLOO_API_KEY:-}${PIP_INDEX_URL:-}"
printf '%s' "$1" > answer.txt
python -IB - "$1" "$2" <<'END'
from pathlib import Path
import errno, sys, subprocess
sys.path.insert(0, "/deps/py")
import toycalc
index, rev = map(int, sys.argv[1:])
assert toycalc.VALUE == rev
assert int(subprocess.check_output(["/tools/node", "-p", "require('/deps/node_modules/toysum')"])) == rev
try:
    Path("/deps/not-writable").touch()
except OSError as exc:
    assert exc.errno == errno.EROFS, exc
else:
    raise RuntimeError("writable dependency tree")
assert Path("answer.txt").read_text() == str(index)
Path("result.txt").write_text(f"{index}:{rev}")
END
""", [(cache, "deps"), (tools, "tools")], [str(i), str(revision)])


class Branches(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory(dir="/tmp")
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.cache = cls.root / "base"
        cls.tools = cls.root / "tools"
        cls.tools.mkdir()
        cls.approved = install(cls.cache, cls.tools, 1)
        cls.source = cls.root / "source"
        cls.source.mkdir()
        for name in LOCKS:
            shutil.copyfile(cls.cache / name, cls.source / name)
        (cls.source / "answer.txt").write_text("0")
        git(cls.source, "init", "-q")
        git(cls.source, "add", ".")
        git(cls.source, "commit", "-qm", "synthetic base")

    def test_ten_branches(self):
        def checkout(i):
            path = self.root / f"job-{i}"
            git(self.root, "clone", "-q", "--no-local", str(self.source), str(path))
            git(path, "checkout", "-qb", f"agent-{i}")
            execute(path, self.cache, self.tools, self.approved, i, 1)
            return path

        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = list(pool.map(checkout, range(1, 11)))
        for i, job in enumerate(jobs, 1):
            self.assertEqual(git(job, "branch", "--show-current"), f"agent-{i}")
            self.assertEqual(git(job, "rev-parse", "HEAD"), git(self.source, "rev-parse", "HEAD"))
            self.assertEqual((job / "answer.txt").read_text(), str(i))
            self.assertEqual((job / "result.txt").read_text(), f"{i}:1")
        self.assertEqual((self.source / "answer.txt").read_text(), "0")
        self.assertEqual(tree(self.cache), self.approved[0])
        changed = jobs[6]
        new = self.root / "v2"
        approved = install(new, self.tools, 2)
        for name in LOCKS:
            shutil.copyfile(new / name, changed / name)
        with self.assertRaisesRegex(ValueError, "changed dependency"):
            preflight(changed, self.cache, self.approved)
        with self.assertRaisesRegex(ValueError, "stale output"):
            execute(changed, new, self.tools, approved, 7, 2)
        # A new output directory would also work. Keep the old evidence outside.
        (changed / "result.txt").rename(self.root / "old-result.txt")
        execute(changed, new, self.tools, approved, 7, 2)
        self.assertEqual((self.root / "old-result.txt").read_text(), "7:1")
        self.assertEqual((changed / "result.txt").read_text(), "7:2")
        self.assertEqual(sum((j / "result.txt").read_text().endswith(":1") for j in jobs), 9)
        self.assertEqual(tree(self.cache), self.approved[0])
        self.assertEqual(tree(new), approved[0])

    def test_lock_changes(self):
        for name in LOCKS:
            with self.subTest(name=name), TemporaryDirectory() as d:
                path = Path(d)
                for lock in LOCKS:
                    shutil.copyfile(self.cache / lock, path / lock)
                with (path / name).open("ab") as f:
                    f.write(b" ")
                with self.assertRaisesRegex(ValueError, "changed dependency"):
                    preflight(path, self.cache, self.approved)

    def test_runtime_mismatch(self):
        tools = self.root / "other-tools"
        tools.mkdir()
        (tools / "node").write_bytes(b"wrong runtime")
        with self.assertRaisesRegex(ValueError, "runtime changed"):
            execute(self.source, self.cache, tools, self.approved, 1, 1)

    def test_same_size_binary(self):
        altered = self.root / "altered"
        shutil.copytree(self.cache, altered)
        binary = altered / "vectors.bin"
        with binary.open("r+b") as f:
            f.seek(-1, 2)
            f.write(b"X")
        self.assertEqual(binary.stat().st_size, 16 * 1024**2)
        with self.assertRaisesRegex(ValueError, "cache changed"):
            preflight(self.source, altered, self.approved)


if __name__ == "__main__":
    unittest.main(verbosity=2)
