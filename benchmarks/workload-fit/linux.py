"""Local disposable Linux tests. All binaries, inputs and dumps are synthetic."""
from decimal import Decimal
from hashlib import sha256
import os
from pathlib import Path
import platform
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
    if (!WIFEXITED(status) || WEXITSTATUS(status) != 42) return 3;
    printf("%.6f %.6f %.6f %ld\n",
        (end.tv_sec-start.tv_sec) + (end.tv_nsec-start.tv_nsec)*1e-9,
        seconds(usage.ru_utime), seconds(usage.ru_stime), usage.ru_maxrss);
    return 0;
}
"""


def measured(meter, binary, mode):
    wall, user, system, peak = run(meter, binary, mode, cwd=binary.parent).split()
    print(mode, f"wall={wall}s user={user}s system={system}s peak={peak} KiB", flush=True)
    return float(wall), int(peak)


def eligible(score, prior, peak, budget):
    return score > prior and peak <= budget


def batch(seconds):
    if len(seconds) != 120 or not all(0 <= s <= 1 for s in seconds):
        raise ValueError("expected 120 seconds on one vCPU")
    held = sum(max(Decimal("0.25"), s) for s in seconds)
    return (held * Decimal("0.045") + Decimal("60") * Decimal("0.015")) * 1000 / 3600


class Workload(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_core(self):
        self.assertEqual(os.confstr("CS_GNU_LIBC_VERSION"), "glibc 2.36")
        self.assertEqual(Path("/proc/sys/kernel/core_pattern").read_text().strip(), "core")
        self.assertEqual(Path("/proc/sys/kernel/core_uses_pid").read_text().strip(), "0")
        job = self.root / "job"
        job.mkdir()
        binary = build(job, """
#include <stdlib.h>
#include <sys/resource.h>
int main(void) {
    struct rlimit r;
    if (getrlimit(RLIMIT_CORE, &r)) return 1;
    r.rlim_cur = 8 * 1024 * 1024;
    if (setrlimit(RLIMIT_CORE, &r)) return 2;
    abort();
}
""", "fixture")
        task = subprocess.run([binary], cwd=job, env={}, timeout=5)
        self.assertEqual(task.returncode, -signal.SIGABRT)
        core = job / "core"
        self.assertTrue(0 < core.stat().st_size < 8 * 1024**2)
        saved = self.root / "report"
        saved.mkdir()
        items = [binary, core, job / "fixture.c"]
        hashes = {p.name: digest(p) for p in items}
        for p in items:
            shutil.copyfile(p, saved / p.name)
        shutil.rmtree(job)
        self.assertEqual(hashes, {p.name: digest(p) for p in saved.iterdir()})
        self.assertIn("CORE (Core file)", run("readelf", "-h", "core", cwd=saved))
        self.assertIn("NT_PRSTATUS", run("readelf", "-n", "core", cwd=saved))
        print(platform.machine(), "glibc 2.36, SIGABRT, ELF notes and three digests verified")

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

    def test_billing_model(self):
        steady = [Decimal("0.25")] * 120
        burst = [1] * 30 + [0] * 90
        self.assertEqual(sum(steady), sum(burst))
        self.assertEqual(batch(steady), Decimal("0.625"))
        self.assertEqual(batch(burst), Decimal("0.90625"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
