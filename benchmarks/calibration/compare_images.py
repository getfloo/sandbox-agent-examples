"""Check the same pinned Python version in two local Linux container images."""
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import subprocess

IMAGES = {
    "slim": "python@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b",
    "alpine": "python@sha256:f78d4aeebc7903c6a445e7480e2d765dc0f67e6d235564e66f1f556172e60612",
}
URL = "https://www.itl.nist.gov/div898/strd/lls/data/LINKS/DATA/Norris.dat"
INPUT = "5ab6906c68a9c4b2eb1661c0cd7d2a09f5a469a6d4e05b6b691f190f5f7b944f"
PROGRAM = Path(__file__).with_name("calibration.py").read_text()
RUN = """
from hashlib import sha256
import json, platform, subprocess, sys
from pathlib import Path
path = Path('/tmp/Norris.dat')
path.write_bytes(sys.stdin.buffer.read())
result = subprocess.run([sys.executable, '-IB', '-c', sys.argv[1], str(path)],
                        capture_output=True, timeout=10)
print(json.dumps(dict(python=platform.python_version(), arch=platform.machine(),
                      executable=sha256(Path(sys.executable).read_bytes()).hexdigest(),
                      input=sha256(path.read_bytes()).hexdigest(),
                      code=result.returncode, log=result.stderr.decode(),
                      output=result.stdout.decode())))
"""


def run(image, data):
    process = subprocess.run(
        ["docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
         "--tmpfs", "/tmp:size=1m", "-i", image, "python", "-IB", "-c", RUN, PROGRAM],
        input=data, stdout=subprocess.PIPE, timeout=35, check=True,
    )
    return json.loads(process.stdout)


def check():
    if os.getenv("DOCKER_HOST") or os.getenv("DOCKER_CONTEXT"):
        raise RuntimeError("use a local Docker context")
    endpoint = subprocess.check_output(
        ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True
    )
    if not endpoint.startswith("unix://"):
        raise RuntimeError("expected a local Docker engine")
    data = subprocess.check_output(["curl", "-fsSL", "--max-time", "30", URL])
    if sha256(data).hexdigest() != INPUT:
        raise ValueError("NIST input changed")
    results = []
    for name, image in IMAGES.items():
        report = run(image, data)
        if report["python"] != "3.12.16" or report["input"] != INPUT or report["code"] != 0:
            raise ValueError("environment, input or exit differed")
        result = json.loads(report["output"])
        if result["observations"] != 36:
            raise ValueError("wrong row count")
        results.append(result)
        print(json.dumps(dict(image=image, name=name, **report), sort_keys=True))
        rejected = run(image, data + b"\n")
        if (rejected["code"] != 2 or rejected["output"] or "fit_started" in rejected["log"]
                or "input_rejected" not in rejected["log"]):
            raise ValueError("changed input reached the fit")
    for key in ("intercept", "slope"):
        if not math.isclose(results[0][key], results[1][key], rel_tol=0, abs_tol=1e-9):
            raise ValueError(f"{key} differs across images")
    print("PASS 2 images, 36 pairs, both coefficients agree within 1e-9")
    print("PASS both changed inputs rejected before fitting")


if __name__ == "__main__":
    check()
