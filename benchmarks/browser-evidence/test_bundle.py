from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from check import Receipt, fingerprint, publish, read


class Export(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pair = (b'screenshot-2', b'trace-2')
        self.receipt = Receipt(2, fingerprint(self.pair))

    def test_interrupted(self):
        publish(self.root, self.receipt, self.pair, interrupt=True)
        with self.assertRaises(FileNotFoundError):
            read(self.root, self.receipt)

    def test_mixed_attempts(self):
        with self.assertRaisesRegex(ValueError, 'differs'):
            publish(self.root, self.receipt, (self.pair[0], b'trace-1'))
        self.assertFalse((self.root / '2/complete.json').exists())

    def test_changed_after_publish(self):
        publish(self.root, self.receipt, self.pair)
        self.assertEqual(read(self.root, self.receipt), self.pair)
        (self.root / '2/page.png').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            read(self.root, self.receipt)

    def test_cannot_overwrite(self):
        publish(self.root, self.receipt, self.pair)
        with self.assertRaises(FileExistsError):
            publish(self.root, self.receipt, self.pair)
