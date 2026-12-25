"""Exercise the released Floo client. No CUDA device, network or provider job."""
from importlib.metadata import version
import os
from unittest.mock import patch

from floo_sandbox import Sandbox, carrier
from floo_sandbox.exception import InvalidError


def main():
    if version("floo-sandbox") != "0.7.0":
        raise RuntimeError("pin floo-sandbox 0.7.0")
    with patch.dict(os.environ, {}, clear=True), \
            patch("socket.socket.connect", side_effect=AssertionError("offline")), \
            patch.object(carrier, "_asked", side_effect=AssertionError("transport")) as wire:
        for device in ("A100", "H100"):
            try:
                Sandbox.create(gpu=device)
            except InvalidError as error:
                if "gpu" not in str(error) or "Sandbox.create" not in str(error):
                    raise
            else:
                raise AssertionError("unexpected GPU support, recheck the contract")
            wire.assert_not_called()
            print(f"{device}: rejected before transport")


if __name__ == "__main__":
    main()
