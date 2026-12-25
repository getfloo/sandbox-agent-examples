"""Export a small, known test artifact. The caller owns the workspace."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory


def save_result(ws, target: Path, expected_size: int, expected_sha256: str):
    """Use a trusted manifest and a single-writer destination outside the workspace."""
    data = ws.read_bytes("result.zip")
    if len(data) != expected_size:
        raise ValueError("wrong artifact length")
    if sha256(data).hexdigest() != expected_sha256:
        raise ValueError("wrong artifact digest")
    with TemporaryDirectory(dir=target.parent) as stage:
        pending = Path(stage) / "pending.zip"
        pending.write_bytes(data)
        if pending.read_bytes() != data:
            raise OSError("local copy changed")
        pending.replace(target)
