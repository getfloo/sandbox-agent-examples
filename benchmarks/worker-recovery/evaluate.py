"""Only execute the fixed, trusted toy notebook below. Local files are not isolation."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest

import nbformat

# Reuse the existing example's local IPC kernel. It closes on context exit.
runner = runpy.run_path(str(Path(__file__).resolve().parents[1] / "kernel-replay/check.py"))
FEATURES = [["a", 1], ["b", 2], ["c", 3], ["d", 4]]
LABELS = {"a": 0, "b": 1, "c": 1, "d": 1}
SOURCE = """
import json
from pathlib import Path
assert {p.name for p in Path.cwd().iterdir()} == {"features.json", "task.ipynb"}
rows = json.loads(Path("features.json").read_text())
print(json.dumps([[key, 2 * x - 5] for key, x in rows]))
"""


def digest(data):
    return sha256(data).hexdigest()


def predict():
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        raw = json.dumps(FEATURES).encode()
        (folder / "features.json").write_bytes(raw)
        cached = nbformat.v4.new_output("stream", name="stdout", text="perfect score")
        cell = nbformat.v4.new_code_cell(SOURCE, outputs=[cached])
        cell.id = "predict"
        notebook = nbformat.v4.new_notebook(cells=[cell])
        path = folder / "task.ipynb"
        nbformat.write(notebook, path)
        loaded = nbformat.read(path, as_version=4)
        if len(loaded.cells) != 1 or loaded.cells[0].source != SOURCE:
            raise ValueError("unapproved code")
        with runner["kernel"](folder) as kernel:
            output = runner["cell"](kernel, SOURCE)
        return json.dumps({"model": digest(SOURCE.encode()), "input": digest(raw),
                           "scores": json.loads(output)}, sort_keys=True).encode()


def grade(data, trusted_hash, threshold):
    if digest(data) != trusted_hash:
        raise ValueError("wrong trace")
    trace = json.loads(data)
    if (trace["model"] != digest(SOURCE.encode()) or
            trace["input"] != digest(json.dumps(FEATURES).encode())):
        raise ValueError("different run")
    keys = [key for key, score in trace["scores"]]
    if sorted(keys) != sorted(LABELS) or any(type(score) is not int for key, score in trace["scores"]):
        raise ValueError("invalid predictions")
    return sum(int(score >= threshold) == LABELS[key] for key, score in trace["scores"])


class Eval(unittest.TestCase):
    def test_replay_after_kernel_exit(self):
        data = predict()
        trusted = digest(data)
        self.assertEqual(grade(data, trusted, 0), 3)
        self.assertEqual(grade(data, trusted, -1), 4)
        with self.assertRaisesRegex(ValueError, "wrong trace"):
            grade(data + b" ", trusted, 0)
        for field, replacement in (("model", "changed"), ("input", "changed"),
                                   ("scores", [["a", 1]] * 4)):
            changed = json.loads(data)
            changed[field] = replacement
            blob = json.dumps(changed).encode()
            with self.assertRaises(ValueError):
                grade(blob, digest(blob), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
