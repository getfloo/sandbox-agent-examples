import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import recover as r


class Recovery(unittest.TestCase):
    def test_replay(self):
        self.assertEqual([len(x) for x in r.INPUTS], [8388608, 8388609])
        r.replay()

    def test_wrong_input(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            r.run(root, "a")
            (root / "0.json").write_bytes((root / "1.json").read_bytes())
            with self.assertRaisesRegex(ValueError, "conflicts"):
                r.run(root, "b")

    def test_budget(self):
        active, warm, storage, extra = r.budget()
        self.assertAlmostEqual(active, .18375)
        self.assertAlmostEqual(warm, .00546875)
        self.assertAlmostEqual(storage, .0334)
        self.assertAlmostEqual(extra, 179500 * .01875 / 3600)
        self.assertEqual(r.budget(wait_minutes=5 / 60)[-1], 0)
        with self.assertRaises(ValueError):
            r.budget(jobs=0)
