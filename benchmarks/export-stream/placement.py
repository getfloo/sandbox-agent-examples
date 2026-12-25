# /// script
# requires-python = ">=3.12"
# dependencies = ["floo-sandbox==0.7.0"]
# ///
"""Test SDK options and a caller's synthetic inventory. No regional deployment."""
import inspect
import os
from importlib.metadata import version
from unittest.mock import Mock, patch

from floo_sandbox import Sandbox, Volume, carrier
from floo_sandbox.exception import InvalidError

REQUIRED = ("compute", "scratch", "checkpoint", "replica", "restore", "logs")
APPROVED = "example-eu-a"  # synthetic label, replace with the approved region ID


def admit(locations, read_input):
    # The caller has to verify the inventory independently before using this check.
    if set(locations) != set(REQUIRED) or any(v != APPROVED for v in locations.values()):
        raise ValueError("unverified placement")
    return read_input()


def options():
    region = {"region": "eu-west-1"}
    for field, run in (
        ("region", lambda: Sandbox.create(**region)),
        ("create_options", lambda: Volume.from_name("results", create_options=region)),
        ("experimental_options", lambda: Volume.objects.create("results", experimental_options=region)),
    ):
        try:
            run()
        except InvalidError as error:
            if field not in str(error):
                raise
        else:
            raise AssertionError(f"recheck {field}")
    for call in (Sandbox.snapshot_filesystem, Sandbox._experimental_snapshot,
                 Sandbox._experimental_from_snapshot):
        if "region" in inspect.signature(call).parameters:
            raise AssertionError("recheck snapshot placement")
    print("3 options refused before transport, no region parameter on 3 snapshot operations")


def policy():
    read_input = Mock(return_value=b"synthetic")
    inventory = dict.fromkeys(REQUIRED, APPROVED)
    cases = [
        {"compute": APPROVED, "checkpoint": APPROVED},
        {**inventory, "scratch": None},
        {**inventory, "checkpoint": "example-eu-b"},
        {**inventory, "replica": "example-us"},
        {**inventory, "restore": "example-eu-b"},
        {**inventory, "logs": "unknown"},
        {**inventory, "new-copy": "unknown"},
    ]
    for case in cases:
        try:
            admit(case, read_input)
        except ValueError as error:
            if str(error) != "unverified placement":
                raise
        else:
            raise AssertionError("unverified job admitted")
    read_input.assert_not_called()
    if admit(inventory, read_input) != b"synthetic":
        raise AssertionError("positive control failed")
    read_input.assert_called_once_with()
    print("7 inventories refused before input, 1 synthetic match")


if __name__ == "__main__":
    if version("floo-sandbox") != "0.7.0":
        raise RuntimeError("use the pinned SDK")
    with patch.dict(os.environ, {}, clear=True), patch(
            "socket.socket.connect", side_effect=AssertionError("offline")), patch.object(
                carrier, "_asked", side_effect=AssertionError("transport")) as transport:
        options()
        policy()
        transport.assert_not_called()
