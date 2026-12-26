"""Local disposable Linux tests. All binaries, inputs and dumps are synthetic."""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import os
from pathlib import Path
import platform
import select
import shutil
import signal
import subprocess
from tempfile import TemporaryDirectory
import unittest


def run(*args, cwd):
    return subprocess.check_output(args, cwd=cwd, text=True, timeout=15).strip()


def build(folder, source, name, *flags):
    unit = folder / (name + ".c")
    unit.write_text(source)
    run("gcc", "-g", "-O0", unit, *flags, "-o", name, cwd=folder)
    return folder / name


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


# Fork from a small C program so the Python launcher does not dominate the peak.
METER = r"""
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
static double seconds(struct timeval t) { return t.tv_sec + t.tv_usec * 1e-6; }
int main(int argc, char **argv) {
    struct timespec start, end;
    struct rusage usage;
    int status;
    clock_gettime(CLOCK_MONOTONIC, &start);
    pid_t pid = fork();
    if (pid < 0) return 1;
    if (pid == 0) {
        execl(argv[1], argv[1], argv[2], (char *)0);
        _exit(127);
    }
    if (wait4(pid, &status, 0, &usage) != pid) return 2;
    clock_gettime(CLOCK_MONOTONIC, &end);
    if (!WIFEXITED(status)) return 3;
    printf("%.6f %.6f %.6f %ld %d\n",
        (end.tv_sec-start.tv_sec) + (end.tv_nsec-start.tv_nsec)*1e-9,
        seconds(usage.ru_utime), seconds(usage.ru_stime), usage.ru_maxrss, WEXITSTATUS(status));
    return 0;
}
"""


@dataclass(frozen=True)
class Sample:
    attempt: str
    wall: float
    cpu: float
    peak: int
    status: int


def sample(meter, binary, mode, attempt):
    wall, user, system, peak, status = run(meter, binary, mode, cwd=binary.parent).split()
    print(attempt, f"wall={wall}s user={user}s system={system}s peak={peak} KiB exit={status}",
          flush=True)
    return Sample(attempt, float(wall), float(user) + float(system), int(peak), int(status))


def accepted(record, winner, expected=42):
    if record.attempt != winner:
        raise ValueError("wrong attempt")
    if record.status != expected:
        raise ValueError("unexpected exit")
    return record.wall, record.peak


def measured(meter, binary, mode):
    return accepted(sample(meter, binary, mode, mode), mode)


def eligible(score, prior, peak, budget):
    return score > prior and peak <= budget


def batch(seconds):
    if len(seconds) != 120 or not all(0 <= s <= 1 for s in seconds):
        raise ValueError("expected 120 seconds on one vCPU")
    held = sum(max(Decimal("0.25"), s) for s in seconds)
    return (held * Decimal("0.045") + Decimal("60") * Decimal("0.015")) * 1000 / 3600


def build_note(path):
    # Compare the entire GNU build-ID note in each of these synthetic ELF files.
    with TemporaryDirectory() as d:
        note = Path(d) / "note"
        run("objcopy", "-O", "binary", "-j", ".note.gnu.build-id", path, note, cwd=path.parent)
        data = note.read_bytes()
        if not data:
            raise ValueError("missing build ID")
        return data


def symbols(binary):
    debug = binary.with_suffix(".debug")
    run("objcopy", "--only-keep-debug", binary, debug, cwd=binary.parent)
    return debug


def verify_pair(folder, expected):
    binary, debug = folder / "fixture", folder / "fixture.debug"
    if build_note(binary) != expected[0] or build_note(debug) != expected[0]:
        raise ValueError("build ID mismatch")
    if (digest(binary), digest(debug)) != expected[1:]:
        raise ValueError("changed bytes")


def verify_core(path, attempt, expected_digest):
    # Only synthetic dumps produced by the trusted fixture in this pinned image.
    # The short argument fits Linux's process note. Never pass secrets here.
    description = run("file", "-b", path.name, cwd=path.parent)
    if f"from './fixture {attempt}'," not in description:
        raise ValueError("wrong crash attempt")
    if digest(path) != expected_digest:
        raise ValueError("changed dump")


def verify_runtime(sysroot, expected):
    for relative, fingerprints in expected.items():
        path = sysroot / relative
        if not path.is_file():
            raise ValueError("missing runtime file")
        if (digest(path), build_note(path)) != fingerprints:
            raise ValueError("runtime mismatch")


def measure_group(binary, count):
    # Each child holds a private allocation until all samples have been collected.
    children = []
    try:
        for _ in range(count):
            child = subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            children.append(child)
        peaks = []
        for child in children:
            if not select.select([child.stdout], [], [], 5)[0]:
                raise TimeoutError("child did not report ready")
            peaks.append(int(child.stdout.readline()))
        samples = []
        for child in children:
            rows = Path(f"/proc/{child.pid}/smaps_rollup").read_text().splitlines()
            [pss] = [int(row.split()[1]) for row in rows if row.startswith("Pss:")]
            samples.append(pss)
        for child in children:
            child.communicate(b"x", timeout=5)
            if child.returncode != 42:
                raise RuntimeError("child did not finish correctly")
        print(f"{count} active, individual peak RSS KiB={peaks}, sampled PSS KiB={samples}, sum={sum(samples)}")
        return max(peaks), sum(samples)
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.wait()
            child.stdin.close()
            child.stdout.close()


class Workload(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_symbols(self):
        # Same filenames on both attempts. Trust the receipt from the original build.
        saved, retry = self.root / "saved", self.root / "retry"
        saved.mkdir()
        retry.mkdir()
        original = build(saved, "int main(void){ return 42; }", "fixture", "-Wl,--build-id")
        debug = symbols(original)
        recorded = (build_note(original), digest(original), digest(debug))
        verify_pair(saved, recorded)
        other = build(retry, "int main(void){ return 43; }", "fixture", "-Wl,--build-id")
        other_debug = symbols(other)
        with self.assertRaisesRegex(ValueError, "build ID"):
            verify_pair(retry, recorded)
        shutil.copyfile(original, other)
        with self.assertRaisesRegex(ValueError, "build ID"):
            verify_pair(retry, recorded)
        shutil.copyfile(debug, other_debug)
        verify_pair(retry, recorded)
        # A changed file can still carry the old build ID.
        with other_debug.open("ab") as f:
            f.write(b"changed")
        self.assertEqual(build_note(other_debug), recorded[0])
        with self.assertRaisesRegex(ValueError, "changed bytes"):
            verify_pair(retry, recorded)
        print("original accepted, rebuilt pair, mixed symbols and changed bytes rejected")

    def test_overlapping_children(self):
        binary = build(self.root, r"""
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
int main(void) {
    size_t bytes = 24 * 1024 * 1024;
    volatile char *buf = malloc(bytes);
    if (!buf) return 1;
    for (size_t i = 0; i < bytes; i += 4096) buf[i] = 1;
    struct rusage usage;
    if (getrusage(RUSAGE_SELF, &usage)) return 2;
    printf("%ld\n", usage.ru_maxrss);
    fflush(stdout);
    if (getchar() != 'x') return 3;
    return 41 + buf[0];
}
""", "hold")
        budget = 36 * 1024  # Illustrative allowance for children only, in KiB.
        serial = [measure_group(binary, 1) for _ in range(2)]
        peak, together = measure_group(binary, 2)
        self.assertLess(max([peak] + [max(pair) for pair in serial]), budget)
        self.assertGreater(together, budget)
        self.assertGreater(together, max(total for _, total in serial))

    def test_core(self):
        self.assertEqual(os.confstr("CS_GNU_LIBC_VERSION"), "glibc 2.36")
        self.assertEqual(Path("/proc/sys/kernel/core_pattern").read_text().strip(), "core")
        self.assertEqual(Path("/proc/sys/kernel/core_uses_pid").read_text().strip(), "0")
        job = self.root / "job"
        job.mkdir()
        binary = build(job, """
#define _GNU_SOURCE
#include <link.h>
#include <gnu/libc-version.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
static int record(struct dl_phdr_info *info, size_t size, void *context) {
    if (info->dlpi_name[0] == '/') puts(info->dlpi_name);
    return 0;
}
int main(void) {
    puts(gnu_get_libc_version());
    dl_iterate_phdr(record, NULL);
    fflush(stdout);
    struct rlimit r;
    if (getrlimit(RLIMIT_CORE, &r)) return 1;
    r.rlim_cur = 8 * 1024 * 1024;
    if (setrlimit(RLIMIT_CORE, &r)) return 2;
    abort();
}
""", "fixture", "-Wl,--build-id")
        debug = symbols(binary)
        recorded = (build_note(binary), digest(binary), digest(debug))

        def crash(directory, attempt):
            task = subprocess.run(["./fixture", attempt], cwd=directory, env={}, timeout=5,
                                  stdout=subprocess.PIPE, text=True)
            self.assertEqual(task.returncode, -signal.SIGABRT)
            dump = directory / "core"
            self.assertTrue(0 < dump.stat().st_size < 8 * 1024**2)
            version, *paths = task.stdout.splitlines()
            self.assertEqual(version, "2.36")
            return dump, paths

        previous = self.root / "previous"
        previous.mkdir()
        shutil.copy2(binary, previous / "fixture")
        self.assertEqual(digest(previous / "fixture"), recorded[1])
        old, _ = crash(previous, "attempt-01")
        core, paths = crash(job, "attempt-02")
        verify_core(old, "attempt-01", digest(old))
        verify_core(core, "attempt-02", digest(core))
        # Even a valid hash of the wrong file must fail before publication.
        with self.assertRaisesRegex(ValueError, "wrong crash attempt"):
            verify_core(old, "attempt-02", digest(old))
        shutil.rmtree(previous)
        saved = self.root / "report"
        saved.mkdir()
        # Only our trusted fixture in the pinned read-only image supplies these paths.
        libraries = [Path(line) for line in paths]
        self.assertEqual(len(libraries), 2)
        [libc] = [p for p in libraries if p.name == "libc.so.6"]
        [loader] = [p for p in libraries if p.name.startswith("ld-linux")]
        sysroot = saved / "sysroot"
        expected = {}
        for path in (libc, loader):
            relative = path.relative_to("/")
            self.assertNotIn("..", relative.parts)
            expected[relative] = digest(path), build_note(path)
            target = sysroot / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        items = [binary, debug, core, job / "fixture.c"]
        hashes = {p.name: digest(p) for p in items}
        for p in items:
            shutil.copyfile(p, saved / p.name)
        shutil.rmtree(job)
        self.assertEqual(hashes, {p.name: digest(p) for p in saved.iterdir() if p.is_file()})
        verify_pair(saved, recorded)
        exported_core = saved / "core"
        verify_core(exported_core, "attempt-02", hashes["core"])
        with exported_core.open("ab") as output:
            output.write(b"extra")
        with self.assertRaisesRegex(ValueError, "changed dump"):
            verify_core(exported_core, "attempt-02", hashes["core"])
        with exported_core.open("r+b") as output:
            output.truncate(exported_core.stat().st_size - len(b"extra"))
        verify_core(exported_core, "attempt-02", hashes["core"])
        print("same binary: stale attempt 01 refused, attempt 02 verified after export, changed dump refused")
        self.assertIn("CORE (Core file)", run("readelf", "-h", "core", cwd=saved))
        self.assertIn("NT_PRSTATUS", run("readelf", "-n", "core", cwd=saved))
        verify_runtime(sysroot, expected)
        exported = sysroot / libc.relative_to("/")
        exported.unlink()
        with self.assertRaisesRegex(ValueError, "missing runtime file"):
            verify_runtime(sysroot, expected)
        shutil.copyfile(loader, exported)
        with self.assertRaisesRegex(ValueError, "runtime mismatch"):
            verify_runtime(sysroot, expected)
        shutil.copyfile(libc, exported)
        verify_runtime(sysroot, expected)
        print(platform.machine(), "glibc 2.36, SIGABRT, core bundle and two runtime files verified")
        print("missing libc and substituted library refused, original restored")

    def test_native(self):
        # Immutable by convention for these trusted local processes.
        base = build(self.root, "int value(void) {return 41;}", "libcost.so", "-shared", "-fPIC")
        approved = digest(base)
        fixed = "extern int value(void); int main(void){return value()+1;}"
        for i in range(10):
            job = self.root / str(i)
            job.mkdir()
            shutil.copyfile(base, job / base.name)
            app = build(job, fixed, "check", "-L.", "-lcost", "-Wl,-rpath,$ORIGIN")
            self.assertEqual(subprocess.run([app], cwd=job, timeout=5).returncode, 42)
        changed = self.root / "0"
        build(changed, "int value(void) {return 0;}", "libcost.so", "-shared", "-fPIC")
        self.assertNotEqual(digest(changed / base.name), approved)
        for i in range(1, 10):
            self.assertEqual(digest(self.root / str(i) / base.name), approved)
        self.assertEqual(digest(base), approved)
        job = self.root / "1"
        binary = job / "check"
        original = digest(binary)
        source = job / "check.c"
        old = digest(source)
        source.write_text(fixed.replace("+1", "+2"))
        self.assertNotEqual(old, digest(source))
        self.assertEqual(original, digest(binary))
        self.assertEqual(subprocess.run([binary], cwd=job, timeout=5).returncode, 42)
        build(job, source.read_text(), "check", "-L.", "-lcost", "-Wl,-rpath,$ORIGIN")
        self.assertNotEqual(original, digest(binary))
        self.assertEqual(subprocess.run([binary], cwd=job, timeout=5).returncode, 43)

    def test_short_job(self):
        binary = build(self.root, """
#include <stdlib.h>
#include <time.h>
#include <unistd.h>
int main(int argc, char **argv) {
    int large = argv[1][0] == 'B';
    size_t bytes = (large ? 48 : 4) * 1024 * 1024;
    volatile char *buf = malloc(bytes);
    if (!buf) return 1;
    for (size_t i=0; i<bytes; i+=4096) buf[i]=1;
    if (large) {
        struct timespec a, b;
        clock_gettime(CLOCK_MONOTONIC, &a);
        do { clock_gettime(CLOCK_MONOTONIC, &b); }
        while ((b.tv_sec-a.tv_sec) + (b.tv_nsec-a.tv_nsec)*1e-9 < 3);
    } else sleep(3);
    return 41 + buf[0];
}
""", "test")
        meter = build(self.root, METER, "meter")
        budget = 32 * 1024
        light, low = measured(meter, binary, "A")
        heavy, high = measured(meter, binary, "B")
        self.assertGreaterEqual(min(light, heavy), 3)
        self.assertGreater(high, low)
        # Scores are synthetic. Both candidates return the expected result.
        self.assertGreater(low, 0)
        self.assertTrue(eligible(91, 90, low, budget))
        self.assertFalse(eligible(92, 91, high, budget))
        self.assertFalse(eligible(91, 91, low, budget))

    def test_attempt(self):
        # A controlled failure, never an OOM. Each process touches a bounded allocation.
        binary = build(self.root, """
#include <stdlib.h>
#include <unistd.h>
int main(int argc, char **argv) {
    int fail = argv[1][0] == 'F';
    size_t bytes = (fail ? 48 : 4) * 1024 * 1024;
    volatile char *buf = malloc(bytes);
    if (!buf) return 1;
    for (size_t i=0; i<bytes; i+=4096) buf[i]=1;
    sleep(3);
    return fail ? 7 : 0;
}
""", "retry")
        meter = build(self.root, METER, "meter")
        failed = sample(meter, binary, "F", "job-1/try-1")
        passed = sample(meter, binary, "P", "job-1/try-2")
        self.assertEqual((failed.status, passed.status), (7, 0))
        self.assertGreaterEqual(min(failed.wall, passed.wall), 3)
        self.assertGreater(failed.peak, passed.peak)
        self.assertGreater(min(failed.cpu, passed.cpu), 0)
        self.assertEqual(accepted(passed, "job-1/try-2", 0), (passed.wall, passed.peak))
        with self.assertRaisesRegex(ValueError, "wrong attempt"):
            accepted(failed, "job-1/try-2", 0)
        with self.assertRaisesRegex(ValueError, "unexpected exit"):
            accepted(failed, "job-1/try-1", 0)
        with self.assertRaisesRegex(ValueError, "wrong attempt"):
            accepted(passed, "job-2/try-2", 0)
        print("retry matched, failed and unrelated samples rejected")

    def test_billing_model(self):
        steady = [Decimal("0.25")] * 120
        burst = [1] * 30 + [0] * 90
        self.assertEqual(sum(steady), sum(burst))
        self.assertEqual(batch(steady), Decimal("0.625"))
        self.assertEqual(batch(burst), Decimal("0.90625"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
