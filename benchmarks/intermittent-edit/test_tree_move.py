import unittest
from unittest.mock import patch

import tree_move as tree


class DirectoryMove(unittest.TestCase):
    def test_one_changed_file_blocks_both(self):
        self.assertEqual(tree.replay("conflict"), ("held", 0))

    def test_unexpected_destination_blocks_both(self):
        self.assertEqual(tree.replay("split"), ("held", 0))

    def test_one_commit_after_lost_reply(self):
        self.assertEqual(tree.replay("lost"), ("verified", 1))

    def test_mismatched_receipt_stays_unresolved(self):
        with patch.object(tree, "reconciled", return_value=False):
            with self.assertRaisesRegex(ValueError, "outcome unknown"):
                tree.replay("lost")

    def test_newer_commit_cannot_count_as_the_expected_one(self):
        with patch.object(tree, "head", return_value="other"):
            self.assertFalse(tree.reconciled(None, "accepted"))


if __name__ == "__main__":
    unittest.main()
