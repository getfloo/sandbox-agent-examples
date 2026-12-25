"""Inspect a real SDK request with a local transport and synthetic credentials."""
from importlib.metadata import version
import os
from unittest.mock import patch
from floo_sandbox import App, Sandbox, carrier


def check():
    if version("floo-sandbox") != "0.7.0":
        raise RuntimeError("use floo-sandbox 0.7.0")
    seen = []

    def reply(kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        if op in {"direct", "session"}:
            return {}, b""
        args, data = carrier.unpacked(body)
        if op == "app":
            return {"app_id": "fixture"}, b""
        seen.append(op)
        if data:
            raise RuntimeError("unexpected payload")
        if op == "create":
            allowed = {"cpu", "memory", "network", "dockerfile", "app_id", "timeout", "if_built"}
            if (set(args) != allowed or args["network"] != {"blocked": True}
                    or args["timeout"] != 120 or args["memory"] != [512, 512]
                    or args["cpu"] != [1, 1] or "fixture" in args["dockerfile"]):
                raise RuntimeError("unexpected guest options")
            return {"sandbox_id": "disposable"}, b""
        if op == "terminate":
            if args != {"sandbox_id": "disposable"}:
                raise RuntimeError("wrong cleanup target")
            return {"exit_code": 0}, b""
        raise RuntimeError(op)

    env = {"FLOO_API_KEY": "fixture", "FLOO_ORG_ID": "org-fixture",
           "FLOO_API_URL": "http://127.0.0.1:1"}
    with patch.dict(os.environ, env, clear=True), patch.object(carrier, "_asked", reply), \
            patch("socket.socket.connect", side_effect=AssertionError("offline")):
        app = App.lookup("fixture", create_if_missing=False)
        try:
            sb = Sandbox.create(app=app, block_network=True, timeout=120, cpu=1, memory=512)
            try:
                raise InterruptedError("controller cancellation")
            finally:
                sb.terminate(wait=True)
        except InterruptedError:
            pass
    if seen != ["create", "terminate"]:
        raise RuntimeError(seen)
    print("SDK mock: cleanup requested on cancellation")


if __name__ == "__main__":
    check()
