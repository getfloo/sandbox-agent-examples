"""Pin the client, reject unsupported options before transport and inspect real requests."""
from importlib.metadata import version
from unittest.mock import patch
from floo_sandbox import App, Sandbox, carrier
from floo_sandbox.exception import InvalidError


def reply(kept, path, body, headers, *, waits):
    op = path.split("/")[-1]
    if op == "direct":
        return {}, b""
    args, data = carrier.unpacked(body)
    if op == "app":
        return {"app_id": "fixture"}, b""
    if op == "create":
        if args["network"] != {"domains": ["mirror.invalid"], "cidrs": []}:
            raise RuntimeError("unexpected allowlist")
        return {"sandbox_id": "fixture"}, b""
    if op == "session":
        return {}, b""
    if op == "terminate":
        return {"exit_code": 0}, b""
    raise RuntimeError(op)


def check():
    if version("floo-sandbox") != "0.7.0":
        raise RuntimeError("use floo-sandbox 0.7.0")
    with patch.object(carrier, "_asked", side_effect=AssertionError("no transport")) as wire:
        for key, value, error in [
            ("network_file_systems", {"/repo": "fixture"}, InvalidError),
            ("include_oidc_identity_token", True, InvalidError),
            ("subnet", "test-only", TypeError),
            ("signature_policy", "test-only", TypeError),
        ]:
            try:
                Sandbox.create(**{key: value})
            except error as exc:
                if key not in str(exc):
                    raise
                print(key, "rejected")
            else:
                raise RuntimeError("review support for " + key)
        wire.assert_not_called()
    with patch.dict("os.environ", {"FLOO_API_KEY": "fixture", "FLOO_ORG_ID": "org-fixture",
                                   "FLOO_API_URL": "http://127.0.0.1:1"}, clear=True):
        with patch.object(carrier, "_asked", reply):
            app = App.lookup("fixture", create_if_missing=False)
            task = Sandbox.create(app=app, outbound_domain_allowlist=["mirror.invalid"])
            task.terminate(wait=True)
            print("one hostname serialized, mocked transport")


if __name__ == "__main__":
    check()
