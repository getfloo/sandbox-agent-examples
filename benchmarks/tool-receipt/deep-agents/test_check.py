import unittest

from check import offline


class TestReport(unittest.TestCase):
    def test_exact_result_and_one_execution(self):
        content, calls = offline()
        self.assertEqual(content, b"400")
        self.assertEqual(calls, ["upload", "upload", "execute", "download"])

    def test_partial_upload(self):
        with self.assertRaisesRegex(RuntimeError, "Upload failed"):
            offline("upload")

    def test_failed_command_even_if_file_exists(self):
        with self.assertRaisesRegex(RuntimeError, "Exit 7"):
            offline("exit")

    def test_lost_reply(self):
        with self.assertRaises(TimeoutError):
            offline("timeout")

    def test_missing_download(self):
        with self.assertRaisesRegex(RuntimeError, "Missing"):
            offline("missing")

    def test_wrong_total_after_exit_zero(self):
        with self.assertRaisesRegex(RuntimeError, "incorrect"):
            offline("stale")


if __name__ == "__main__":
    unittest.main()
