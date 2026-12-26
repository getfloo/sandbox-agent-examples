"""Interpret a synthetic Android runner record. No emulator, APK or device required."""
from dataclasses import dataclass, replace
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree


@dataclass(frozen=True)
class Capture:
    # One trusted runner records these stages for one serial and invocation.
    run: str
    serial: str
    boot_before: str
    boot_after: str
    accelerated: bool
    booted: bool
    installed: bool
    test_exit: int | None
    xml: str
    log: str
    log_exit: int | None


def capture_log(record, destination):
    """For a trusted runner with a fresh, private path per invocation."""
    command = ["adb", "-s", record.serial, "logcat", "-d", "-v", "raw", "SyncCheck:I", "*:S"]
    with destination.open("xb") as output:
        try:
            status = subprocess.run(command, stdout=output, timeout=10).returncode
        except subprocess.TimeoutExpired:
            status = None
    text = destination.read_text(errors="replace")
    return replace(record, log=text, log_exit=status)


def classify(record, run, serial, boot, case):
    if (record.run, record.serial) != (run, serial):
        return "wrong capture"
    if not record.accelerated:
        return "acceleration unavailable"
    if not record.booted:
        return "boot incomplete"
    if not boot or (record.boot_before, record.boot_after) != (boot, boot):
        return "unconfirmed boot"
    if not record.installed:
        return "install failed"
    if record.log_exit != 0:
        return "capture failed"
    if record.test_exit is None or f"finished {run} {boot} {case}" not in record.log.splitlines():
        return "incomplete"
    try:
        suite = ElementTree.fromstring(record.xml)
    except ElementTree.ParseError:
        return "incomplete"
    # This synthetic runner wraps the test output with its own launch metadata.
    if suite.tag != "testsuite" or len(suite) == 0:
        return "incomplete"
    if (suite.get("run"), suite.get("boot")) != (run, boot):
        return "wrong capture"
    tests = suite.findall(".//testcase")
    if len(tests) != 1 or tests[0].get("name") != case:
        return "incomplete"
    test = tests[0]
    if test.find("skipped") is not None or test.find("error") is not None:
        return "incomplete"
    if test.find("failure") is not None:
        return "assertion failed"
    return "passed" if record.test_exit == 0 else "incomplete"


class Android(unittest.TestCase):
    def setUp(self):
        self.ok = Capture("run-8", "emulator-5554", "b1", "b1", True, True, True, 0,
                          '<testsuite run="run-8" boot="b1"><testcase name="sync"/></testsuite>',
                          "finished run-8 b1 sync", 0)

    def check(self, expected, **changes):
        self.assertEqual(classify(replace(self.ok, **changes), "run-8", "emulator-5554", "b1", "sync"),
                         expected)

    def test_setup_precedes_results(self):
        self.check("acceleration unavailable", accelerated=False)
        self.check("boot incomplete", booted=False)
        self.check("install failed", installed=False)

    def test_capture_identity(self):
        self.check("wrong capture", run="run-7")
        self.check("wrong capture", serial="emulator-5556")
        self.check("incomplete", log="finished run-7 b1 sync")
        self.check("incomplete", xml=self.ok.xml.replace("sync", "other"))

    def test_same_serial_after_restart(self):
        def retry(record):
            return classify(record, "run-8", "emulator-5554", "b2", "sync")

        self.check("unconfirmed boot", boot_after="b2")
        self.check("unconfirmed boot", boot_after="")
        self.assertEqual(retry(self.ok), "unconfirmed boot")
        fresh = replace(self.ok, boot_before="b2", boot_after="b2",
                        log="finished run-8 b2 sync", xml=self.ok.xml.replace("b1", "b2"))
        self.assertEqual(retry(replace(fresh, xml=self.ok.xml)), "wrong capture")
        self.assertEqual(retry(replace(fresh, log=self.ok.log)), "incomplete")
        self.assertEqual(retry(replace(fresh, xml=fresh.xml.replace("testsuite", "unrelated"))),
                         "incomplete")
        self.assertEqual(retry(fresh), "passed")

    def test_missing_and_skipped(self):
        for xml in ("", "<testsuite/>", "<testsuite>", self.ok.xml.replace("/>", "><skipped/></testcase>")):
            self.check("incomplete", xml=xml)
        self.check("incomplete", test_exit=None)
        self.check("incomplete", test_exit=1)

    def test_capture_command(self):
        # Supply synthetic bytes even on failure. No installed adb or device required.
        for code in (0, 1, None):
            def fake(command, *, stdout, timeout):
                self.assertEqual(command, ["adb", "-s", "emulator-5554", "logcat", "-d",
                                           "-v", "raw", "SyncCheck:I", "*:S"])
                stdout.write(b"finished run-8 b1 sync\n")
                if code is None:
                    raise subprocess.TimeoutExpired(command, timeout)
                return subprocess.CompletedProcess(command, code)

            with self.subTest(code=code), TemporaryDirectory() as folder, patch("subprocess.run", fake):
                path = Path(folder) / "run-8-b1.log"
                blank = replace(self.ok, log="", log_exit=None)
                result = capture_log(blank, path)
                self.assertEqual(path.read_bytes(), b"finished run-8 b1 sync\n")
                self.assertEqual(classify(result, "run-8", "emulator-5554", "b1", "sync"),
                                 "passed" if code == 0 else "capture failed")
                with self.assertRaises(FileExistsError):
                    capture_log(blank, path)

    def test_retry_same_boot(self):
        # The same emulator can run the same test twice without rebooting.
        new_xml = self.ok.xml.replace("run-8", "run-9")
        retry = replace(self.ok, run="run-9", xml=new_xml)
        self.assertEqual(classify(retry, "run-9", retry.serial, "b1", "sync"), "incomplete")
        fresh = replace(retry, log=retry.log + "\nfinished run-9 b1 sync")
        self.assertEqual(classify(fresh, "run-9", retry.serial, "b1", "sync"), "passed")

    def test_result(self):
        self.check("passed")
        self.check("assertion failed", test_exit=1,
                   xml='<testsuite run="run-8" boot="b1"><testcase name="sync"><failure/></testcase></testsuite>')


if __name__ == "__main__":
    unittest.main(verbosity=2)
