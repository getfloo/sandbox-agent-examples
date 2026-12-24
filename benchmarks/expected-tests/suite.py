"""Trusted, synthetic suite. Write a small, explicit subset of JUnit XML."""
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


class Shipping(unittest.TestCase):
    @staticmethod
    def fee(total):
        return 0 if total >= 5000 else 599

    def test_below(self):
        self.assertEqual(self.fee(4999), 599)

    def test_cutoff(self):
        self.assertEqual(self.fee(5000), 0)

    def test_above(self):
        self.assertEqual(self.fee(5001), 0)


class Record(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.xml = ET.Element("testsuite", name="shipping")

    def startTest(self, test):
        super().startTest(test)
        self.case = ET.SubElement(self.xml, "testcase", classname="Shipping",
                                  name=test.id().split(".")[-1])

    def addFailure(self, test, err):
        super().addFailure(test, err)
        ET.SubElement(self.case, "failure")

    def addError(self, test, err):
        super().addError(test, err)
        ET.SubElement(self.case, "error")

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        ET.SubElement(self.case, "skipped")


if __name__ == "__main__":
    mode = sys.argv[1]
    names = unittest.defaultTestLoader.getTestCaseNames(Shipping)
    if mode == "filtered":
        names.remove("test_cutoff")
    elif mode == "skipped":
        Shipping.test_cutoff = unittest.skip("fixture")(Shipping.test_cutoff)
    elif mode != "all":
        raise ValueError(mode)
    result = Record()
    unittest.TestSuite(Shipping(n) for n in names).run(result)
    result.xml.set("tests", str(result.testsRun))
    Path("report.xml").write_bytes(ET.tostring(result.xml))
    sys.exit(0 if result.wasSuccessful() else 1)
