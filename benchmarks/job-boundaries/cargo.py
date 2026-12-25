"""Compile a trusted synthetic crate offline and separate two cache owners."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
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
    for project, expected in (("project-A", False), ("project-A", True), ("project-B", False)):
        target = folder / key(project, *args[1:])
        result = run("cargo", "build", "--frozen", "--message-format=json",
                     env={**env, "CARGO_TARGET_DIR": str(target)}, cwd=root)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        [build] = [e for e in events if e["reason"] == "compiler-artifact" and e["executable"]]
        if build["fresh"] != expected or run(build["executable"], env=env, cwd=root).stdout != "42\n":
            raise RuntimeError("wrong cache or output")
        print(project, "fresh", build["fresh"], "output 42")
