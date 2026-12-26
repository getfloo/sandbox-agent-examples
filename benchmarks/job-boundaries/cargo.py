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


def key(namespace, lock, compiler, target, profile, features=(), rustflags=()):
    data = [namespace, sha256(lock).hexdigest(), compiler, target, profile, sorted(features), list(rustflags)]
    return sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


def tree_digest(target):
    # Only the tiny trusted crate, with writers stopped. Reject links and special files.
    if target.is_symlink() or not target.is_dir():
        raise ValueError("missing target directory")
    rows = []
    for path in sorted(target.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("unexpected cache entry")
        digest = sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        rows.append([path.relative_to(target).as_posix(), path.stat().st_mode, digest])
    return sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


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
        for change in (volume.batch_upload, lambda: volume.remove_file("fixture")):
            with unittest.TestCase().assertRaises(exception.InvalidError):
                change()
        print("read-only handle refused upload and removal")

with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    env = {**os.environ, "CARGO_HOME": str(folder / "cargo"), "CARGO_NET_OFFLINE": "true"}
    # Neutralize inherited overrides so the dispatcher owns compiler and flag selection.
    for name in ("RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS", "RUSTC", "RUSTC_WRAPPER",
                 "RUSTC_WORKSPACE_WRAPPER", "CARGO_BUILD_TARGET_DIR", "CARGO_BUILD_BUILD_DIR"):
        env.pop(name, None)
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

    # The controller keeps these trusted records outside writable Cargo directories.
    seals = {}

    def verify_cache(cache):
        target = folder / cache
        if cache in seals:
            if tree_digest(target) != seals[cache]:
                raise ValueError("cache content changed")
        elif target.exists() or target.is_symlink():
            raise ValueError("no trusted cache record")

    def build(project, attempt, expected, barrier=None, *, triple=host, features=(),
              rustflags=(), requested=None):
        # The trusted dispatcher supplies project and inputs. Treat a caller's cache ID as a hint.
        cache = key(project, (root / "Cargo.lock").read_bytes(), rust, triple, "debug", features, rustflags)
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
        verify_cache(cache)
        target = folder / cache
        command = "build" if triple == host else "check"
        flags = ["--features", ",".join(features)] if features else []
        result = run("cargo", command, "--frozen", "--message-format=json",
                     "--target", triple, *flags,
                     env={**env, "CARGO_TARGET_DIR": str(target),
                          "CARGO_ENCODED_RUSTFLAGS": "\x1f".join(rustflags)}, cwd=root)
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
        seals[cache] = tree_digest(target)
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
    # Same file name under two independent, dispatcher-selected target directories.
    second = key("project-B", *args[1:])
    a_file = folder / first / host / "debug" / "fixture.d"
    b_file = folder / second / host / "debug" / "fixture.d"
    if a_file.samefile(b_file):
        raise RuntimeError("shared writable file")
    b_file.write_bytes(b"project B only")
    verify_cache(first)
    with checks.assertRaisesRegex(ValueError, "cache content changed"):
        verify_cache(second)
    stale_compiler = key(args[0], lock, rust + "old", host, "debug")
    for supplied, flags in ((stale_compiler, ()), (first, ("-Copt-level=1",))):
        with checks.assertRaisesRegex(ValueError, "different build inputs"):
            build("project-A", "stale", False, requested=supplied, rustflags=flags)
    if not build("project-A", "flags", False, rustflags=("-Copt-level=1",)):
        raise RuntimeError("flag-specific build failed")
    verify_cache(first)
    print("one writer, six builds verified, separate project writes, stale compiler and flags rejected")
    if other:
        if not (build("project-A", "a6", False, triple=other) and
                build("project-A", "a7", True, triple=other)):
            raise RuntimeError("unexpected contention")

    # Damage a non-executable entry without changing its length. Refuse before Cargo runs.
    data = a_file.read_bytes()
    a_file.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    with checks.assertRaisesRegex(ValueError, "cache content changed"):
        build("project-A", "damaged", True, requested=first)
    with closing(sqlite3.connect(registry)) as db:
        checks.assertEqual(db.execute("SELECT attempt FROM writers WHERE cache=?",
                                      (first,)).fetchone(), ("damaged",))
    print("same-size damage rejected, writer key held for inspection")

    manifest = root / "Cargo.toml"
    manifest.write_text(manifest.read_text().replace('version="1.0.0"', 'version="1.0.1"'))
    run("cargo", "generate-lockfile", "--offline", env=env, cwd=root)
    if (root / "Cargo.lock").read_bytes() == lock:
        raise RuntimeError("unchanged lock")
    with checks.assertRaisesRegex(ValueError, "cache belongs to different build inputs"):
        build("project-A", "stale-lock", False, requested=first)
    print("four stale keys rejected: project, feature, target, lock")
