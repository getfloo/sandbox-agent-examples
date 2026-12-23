import unittest
from patch_guard import PATCH, example, git, replay, restore


class Guard(unittest.TestCase):
    def test_applicable_but_stale(self):
        replay()

    def test_changed_inputs(self):
        for name in ('dependencies.lock', 'check.py', 'shipping.py', 'untracked.txt'):
            with self.subTest(name=name), example() as (_, repo, record):
                (repo / name).write_text('changed')
                before = (repo / 'shipping.py').read_bytes()
                with self.assertRaisesRegex(ValueError, 'workspace changed'):
                    restore(repo, record, PATCH)
                self.assertEqual((repo / 'shipping.py').read_bytes(), before)

    def test_different_patch(self):
        with example() as (_, repo, record):
            with self.assertRaisesRegex(ValueError, 'patch changed'):
                restore(repo, record, PATCH.replace(b'>=', b'=='))
            self.assertEqual(git(repo, 'status', '--porcelain'), b'')
