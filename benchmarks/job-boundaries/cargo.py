"""Compile a trusted synthetic crate offline and separate two cache owners."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from threading import Barrier
import unittest
from tempfile import TemporaryDirectory


def run(*args, env, cwd):
    return subprocess.run(args, cwd=cwd, env=env, timeout=60, capture_output=True,
                          text=True, check=True)


def key(namespace, lock, compiler, target, profile, features=()):
    data = [namespace, sha256(lock).hexdigest(), compiler, target, profile, sorted(features)]
    return sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


parser = argparse.ArgumentParser()
parser.add_argument("--check-target", help="another installed Rust target for cargo check")
parser.add_argument("--check-sdk", action="store_true", help="check the Python 0.7.0 read-only handle")
options = parser.parse_args()
other = options.check_target

if options.check_sdk:
    from importlib.metadata import version
    from unittest.mock import patch
    from floo_sandbox import Volume, exception

    if version("floo-sandbox") != "0.7.0":
        raise RuntimeError("expected floo-sandbox 0.7.0")
    with patch("socket.socket.connect", side_effect=AssertionError("offline")):
        volume = Volume.from_id("synthetic-cache").read_only()
        try:
            volume.remove_file("fixture")
        except exception.InvalidError as error:
            print("read-only handle:", error)
        else:
            raise RuntimeError("unexpected write")

with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    env = {**os.environ, "CARGO_HOME": str(folder / "cargo"), "CARGO_NET_OFFLINE": "true"}
    root = folder / "crate"
    (root / "src").mkdir(parents=True)
    (root / "Cargo.toml").write_text('[package]\nname="fixture"\nversion="1.0.0"\nedition="2021"\n[features]\nextra=[]\n')
    (root / "src/main.rs").write_text('fn main(){println!("{}", if cfg!(feature="extra") {43} else {42});}\n')
    run("cargo", "generate-lockfile", "--offline", env=env, cwd=root)
    lock = (root / "Cargo.lock").read_bytes()
    rust = run("rustc", "-vV", env=env, cwd=root).stdout
    host = next(line[6:] for line in rust.splitlines() if line.startswith("host: "))
    if other:
        targets = run("rustc", "--print", "target-list", env=env, cwd=root).stdout.splitlines()
        if other == host or other not in targets:
            raise ValueError("supply a different built-in Rust target")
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

    def build(project, attempt, expected, barrier=None, *, triple=host, features=(), requested=None):
        # The trusted dispatcher supplies project and inputs. Treat a caller's cache ID as a hint.
        cache = key(project, (root / "Cargo.lock").read_bytes(), rust, triple, "debug", features)
        if requested is not None and cache != requested:
            raise ValueError("cache belongs to different build inputs")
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
        command = "build" if triple == host else "check"
        flags = ["--features", ",".join(features)] if features else []
        result = run("cargo", command, "--frozen", "--message-format=json",
                     "--target", triple, *flags,
                     env={**env, "CARGO_TARGET_DIR": str(target)}, cwd=root)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        [artifact] = [e for e in events if e["reason"] == "compiler-artifact"]
        if artifact["fresh"] != expected or sorted(artifact["features"]) != sorted(features):
            raise RuntimeError("wrong cache or features")
        label = "checked only"
        if command == "build":
            binary = Path(artifact["executable"])
            if not binary.is_relative_to(target / triple):
                raise RuntimeError("wrong output directory")
            label = "43" if features else "42"
            if run(binary, env=env, cwd=root).stdout != label + "\n":
                raise RuntimeError("wrong output")
        print(project, triple, "fresh", artifact["fresh"], label)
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
    checks = unittest.TestCase()
    for project, triple, features in (("project-B", host, ()), ("project-A", host, ("extra",)),
                                      ("project-A", other or "different-target", ())):
        with checks.assertRaisesRegex(ValueError, "cache belongs to different build inputs"):
            build(project, "stale", False, triple=triple, features=features, requested=first)
    if not (build("project-A", "a4", False, features=("extra",)) and
            build("project-A", "a5", True, requested=first)):
        raise RuntimeError("unexpected contention")
    print("one writer, five verified binaries")
    if other:
        if not (build("project-A", "a6", False, triple=other) and
                build("project-A", "a7", True, triple=other)):
            raise RuntimeError("unexpected contention")

    manifest = root / "Cargo.toml"
    manifest.write_text(manifest.read_text().replace('version="1.0.0"', 'version="1.0.1"'))
    run("cargo", "generate-lockfile", "--offline", env=env, cwd=root)
    if (root / "Cargo.lock").read_bytes() == lock:
        raise RuntimeError("unchanged lock")
    with checks.assertRaisesRegex(ValueError, "cache belongs to different build inputs"):
        build("project-A", "stale-lock", False, requested=first)
    print("four stale keys rejected: project, feature, target, lock")
