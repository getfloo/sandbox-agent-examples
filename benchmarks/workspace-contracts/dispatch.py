"""Offline controller checks. Synthetic approval, artifact and clock. No registry."""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


INPUT = b'{"items":[{"units":3,"cents":14}]}'
REPOSITORY = "registry.invalid/tests"


def digest(data):
    return "sha256:" + sha256(data).hexdigest()


# Only the fields used in this synthetic index. These payloads are not runnable images.
MANIFESTS = {"amd64": b"synthetic x86 manifest", "arm64": b"synthetic arm manifest"}
INDEX = json.dumps({"manifests": [
    {"platform": {"os": "linux", "architecture": arch},
     "digest": digest(data), "size": len(data)}
    for arch, data in MANIFESTS.items()
]}).encode()


def matches(approval, index, manifest):
    if approval.image != REPOSITORY + "@" + digest(index):
        return False
    selected = [entry for entry in json.loads(index)["manifests"]
                if entry["platform"] == {"os": "linux", "architecture": approval.arch}]
    return (len(selected) == 1 and selected[0]["size"] == len(manifest)
            and selected[0]["digest"] == approval.child == digest(manifest))


# Fixed local consumer. No code from the input or image is executed.
CONSUMER = """import json
from pathlib import Path
rows = json.loads(Path("input.json").read_bytes())["items"]
print(sum(row["units"] * row["cents"] for row in rows))
"""


@dataclass(frozen=True)
class Approval:
    image: str
    revision: int
    arch: str
    child: str

    def statement(self):
        return json.dumps([self.image, self.revision, "linux", self.arch, self.child]).encode()


@dataclass(frozen=True)
class Grant:
    job: str
    attempt: int
    machine: str
    bucket: str
    key: str
    digest: str
    expires: int


def ssl(*args, data=None, check=True):
    return subprocess.run(["openssl", *args], input=data, capture_output=True,
                          timeout=15, check=check)


class Dispatch(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.index, self.manifest = INDEX, MANIFESTS["amd64"]
        self.approved = Approval(REPOSITORY + "@" + digest(INDEX), 1, "amd64", digest(self.manifest))
        self.assignment = ("run-7", 1, "machine-a")
        self.grant = Grant(*self.assignment, "lesson-inputs", "fixtures/items-v1.json", sha256(INPUT).hexdigest(), 20)
        self.clock = 10
        self.objects = {(self.grant.bucket, self.grant.key): INPUT}
        self.reads = self.starts = 0
        self.key = self.root / "key.pem"
        self.public = self.root / "public.pem"
        self.signature = self.root / "approval.sig"
        self.rotate()
        self.sign(self.approved)

    def rotate(self):
        ssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
            "-out", self.key)
        ssl("pkey", "-in", self.key, "-pubout", "-out", self.public)

    def sign(self, approval):
        ssl("dgst", "-sha256", "-sign", self.key, "-out", self.signature,
            data=approval.statement())

    def authorized(self, approval, grant):
        # The controller owns the active policy, grant, public key and clock.
        if not grant or not approval or approval != self.approved or grant != self.grant:
            return False
        if (grant.job, grant.attempt, grant.machine) != self.assignment:
            return False
        if self.clock >= grant.expires:
            return False
        result = ssl("dgst", "-sha256", "-verify", self.public,
                     "-signature", self.signature, data=approval.statement(), check=False)
        return result.returncode == 0 and matches(approval, self.index, self.manifest)

    def run_job(self, approval, grant, after_copy=lambda path: None):
        if not self.authorized(approval, grant):
            return "denied"
        self.reads += 1
        data = self.objects[grant.bucket, grant.key]
        if sha256(data).hexdigest() != grant.digest:
            return "wrong input"
        with TemporaryDirectory(dir=self.root) as tmp:
            path = Path(tmp) / "input.json"
            path.write_bytes(data)
            after_copy(path)
            if not self.authorized(approval, grant):
                return "denied"
            if sha256(path.read_bytes()).hexdigest() != grant.digest:
                return "wrong input"
            self.starts += 1
            return subprocess.check_output([sys.executable, "-ISB", "-c", CONSUMER],
                                           cwd=tmp, env={}, text=True, timeout=10).strip()

    def tearDown(self):
        self.assertFalse(any(p.is_dir() for p in self.root.iterdir()))

    def test_new_policy_same_image(self):
        old = self.approved
        self.approved = replace(old, revision=2)
        self.assertEqual(self.run_job(old, self.grant), "denied")
        # Relabelling the old approval does not sign the new revision.
        self.assertEqual(self.run_job(self.approved, self.grant), "denied")
        self.assertEqual((self.reads, self.starts), (0, 0))
        self.sign(self.approved)
        self.assertEqual(self.run_job(self.approved, self.grant), "42")

    def test_key_changed_during_copy(self):
        self.assertEqual(self.run_job(self.approved, self.grant, lambda path: self.rotate()), "denied")
        self.assertEqual((self.reads, self.starts), (1, 0))

    def test_replaced_image_needs_signature(self):
        other = "registry.invalid/tests@sha256:" + sha256(b"other manifest").hexdigest()
        self.approved = replace(self.approved, image=other)
        self.assertEqual(self.run_job(self.approved, self.grant), "denied")
        self.assertEqual(self.reads, 0)

    def test_other_platform_in_same_index(self):
        self.manifest = MANIFESTS["arm64"]
        self.assertEqual(self.run_job(self.approved, self.grant), "denied")
        self.approved = replace(self.approved, arch="arm64", child=digest(self.manifest))
        self.assertEqual(self.run_job(self.approved, self.grant), "denied")
        self.assertEqual(self.reads, 0)
        self.sign(self.approved)
        self.assertEqual(self.run_job(self.approved, self.grant), "42")

    def test_duplicate_platform_is_ambiguous_for_this_policy(self):
        index = json.loads(self.index)
        index["manifests"].append(index["manifests"][0])
        self.index = json.dumps(index).encode()
        self.approved = replace(self.approved, image=REPOSITORY + "@" + digest(self.index))
        self.sign(self.approved)
        self.assertEqual(self.run_job(self.approved, self.grant), "denied")
        self.assertEqual(self.reads, 0)

    def test_manifest_changes_while_staging(self):
        def change(path):
            self.manifest = MANIFESTS["arm64"]

        self.assertEqual(self.run_job(self.approved, self.grant, change), "denied")
        self.assertEqual((self.reads, self.starts), (1, 0))

    def test_assignment_changes_during_read(self):
        original = self.grant

        def replace_machine(path):
            self.assignment = ("run-7", 2, "machine-b")

        self.assertEqual(self.run_job(self.approved, original, replace_machine), "denied")
        self.assertEqual((self.reads, self.starts), (1, 0))
        # Extending time alone must not authorize the replacement.
        self.grant = replace(original, expires=30)
        self.assertEqual(self.run_job(self.approved, self.grant), "denied")
        self.grant = replace(original, attempt=2, machine="machine-b", expires=30)
        self.assertEqual(self.run_job(self.approved, original), "denied")
        self.assertEqual(self.reads, 1)
        self.assertEqual(self.run_job(self.approved, self.grant), "42")
        self.assertEqual((self.reads, self.starts), (2, 1))

    def test_wrong_assignment_or_bucket(self):
        for wrong in (replace(self.grant, attempt=2), replace(self.grant, machine="machine-b")):
            self.assignment = (wrong.job, wrong.attempt, wrong.machine)
            self.assertEqual(self.run_job(self.approved, self.grant), "denied")
        self.assignment = ("run-7", 1, "machine-a")
        self.objects["other-bucket", self.grant.key] = INPUT
        wrong_bucket = replace(self.grant, bucket="other-bucket")
        self.assertEqual(self.run_job(self.approved, wrong_bucket), "denied")
        self.assertEqual((self.reads, self.starts), (0, 0))

    def test_expired_before_read(self):
        self.clock = self.grant.expires
        self.assertEqual(self.run_job(self.approved, self.grant), "denied")
        self.assertEqual((self.reads, self.starts), (0, 0))

    def test_expiry_after_copy_and_renewal(self):
        old = self.grant

        def expire(path):
            self.clock = old.expires

        self.assertEqual(self.run_job(self.approved, old, expire), "denied")
        self.assertEqual((self.reads, self.starts), (1, 0))
        self.grant = replace(old, expires=30)
        self.assertEqual(self.run_job(self.approved, old), "denied")
        self.assertEqual(self.run_job(self.approved, self.grant), "42")
        self.assertEqual((self.reads, self.starts), (2, 1))

    def test_wrong_job_or_object(self):
        for wrong in (replace(self.grant, job="run-8"), replace(self.grant, key="other")):
            self.assertEqual(self.run_job(self.approved, wrong), "denied")
        self.assertEqual((self.reads, self.starts), (0, 0))

    def test_changed_staged_file(self):
        result = self.run_job(self.approved, self.grant, lambda path: path.write_bytes(b"{}"))
        self.assertEqual(result, "wrong input")
        self.assertEqual(self.starts, 0)

    def test_changed_response(self):
        self.objects[self.grant.bucket, self.grant.key] = INPUT.replace(b"14", b"15")
        self.assertEqual(self.run_job(self.approved, self.grant), "wrong input")
        self.assertEqual(self.starts, 0)


if __name__ == "__main__":
    unittest.main()
