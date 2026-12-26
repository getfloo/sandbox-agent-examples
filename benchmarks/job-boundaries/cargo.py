"""Compile a trusted synthetic crate offline and separate two cache owners."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from threading import Barrier
from tempfile import TemporaryDirectory


def run(*args, env, cwd):
    return subprocess.run(args, cwd=cwd, env=env, timeout=60, capture_output=True,
                          text=True, check=True)


def key(namespace, lock, compiler, target, profile):
    data = [namespace, sha256(lock).hexdigest(), compiler, target, profile]
    return sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    env = {**os.environ, "CARGO_HOME": str(folder / "cargo"), "CARGO_NET_OFFLINE": "true"}
    root = folder / "crate"
    (root / "src").mkdir(parents=True)
    (root / "Cargo.toml").write_text('[package]\nname="fixture"\nversion="1.0.0"\nedition="2021"\n')
    (root / "src/main.rs").write_text('fn main(){println!("42");}\n')
    run("cargo", "generate-lockfile", "--offline", env=env, cwd=root)
    lock = (root / "Cargo.lock").read_bytes()
    rust = run("rustc", "-vV", env=env, cwd=root).stdout
    host = next(line[6:] for line in rust.splitlines() if line.startswith("host: "))
    args = ("project-A", lock, rust, host, "debug")
    first = key(*args)
    variants = {first}
    for i in range(5):
        parts = list(args)
        parts[i] += b"x" if i == 1 else "x"
        variants.add(key(*parts))
    if len(variants) != 6:
        raise RuntimeError("shared key")

    # Keep ownership in the dispatcher, outside any mounted target directory.
    registry = folder / "dispatcher.db"
    with closing(sqlite3.connect(registry)) as db:
        db.execute("CREATE TABLE writers (cache TEXT PRIMARY KEY, attempt TEXT NOT NULL)")

    def release(cache, attempt):
        with closing(sqlite3.connect(registry)) as db, db:
            return db.execute("DELETE FROM writers WHERE cache=? AND attempt=?",
                              (cache, attempt)).rowcount

    def build(project, attempt, expected, barrier=None):
        cache = key(project, *args[1:])
        with closing(sqlite3.connect(registry)) as db, db:
            claimed = db.execute("INSERT OR IGNORE INTO writers VALUES (?, ?)",
                                 (cache, attempt)).rowcount
        if barrier:
            barrier.wait(timeout=10)  # Both admission decisions precede the first build.
            if not claimed and release(cache, attempt):
                raise RuntimeError("contender released another attempt")
            barrier.wait(timeout=10)  # The owner still held the key during that release.
        if not claimed:
            return False
        target = folder / cache
        result = run("cargo", "build", "--frozen", "--message-format=json",
                     env={**env, "CARGO_TARGET_DIR": str(target)}, cwd=root)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        [build] = [e for e in events if e["reason"] == "compiler-artifact" and e["executable"]]
        if build["fresh"] != expected or run(build["executable"], env=env, cwd=root).stdout != "42\n":
            raise RuntimeError("wrong cache or output")
        print(project, "fresh", build["fresh"], "output 42")
        # A failed build leaves the key blocked until the controller inspects it.
        if release(cache, attempt) != 1:
            raise RuntimeError("lost ownership")
        return True

    ready = Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(build, "project-A", name, False, ready) for name in ("a1", "a2")]
        if sum(f.result() for f in attempts) != 1:
            raise RuntimeError("expected one admitted writer")
    if not build("project-A", "a3", True) or not build("project-B", "b1", False):
        raise RuntimeError("unexpected contention")
    print("two competing requests, one writer, three verified binaries")
