"""Pin the client, reject unsupported options before transport and inspect real requests."""
from functools import partial
from importlib.metadata import version
from unittest.mock import patch
from floo_sandbox import App, Sandbox, carrier
from floo_sandbox.exception import InvalidError


def reply(requests, kept, path, body, headers, *, waits):
    op = path.split("/")[-1]
    if op == "direct":
        return {}, b""
    args, data = carrier.unpacked(body)
    if op == "app":
        return {"app_id": "fixture"}, b""
    if op == "create":
        requests.append(args["network"])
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
            ("architecture", "arm64", TypeError),
            ("arch", "x86_64", TypeError),
            ("platform", "linux/arm64", TypeError),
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
    requests = []
    with patch.dict("os.environ", {"FLOO_API_KEY": "fixture", "FLOO_ORG_ID": "org-fixture",
                                   "FLOO_API_URL": "http://127.0.0.1:1"}, clear=True):
        with patch.object(carrier, "_asked", partial(reply, requests)):
            app = App.lookup("fixture", create_if_missing=False)
            try:
                Sandbox.create(app=app, block_network=True, outbound_domain_allowlist=["mirror.invalid"])
            except InvalidError as exc:
                if "block_network" not in str(exc):
                    raise
                print("block plus allowlist rejected")
            else:
                raise RuntimeError("expected conflicting network options to fail")
            task = Sandbox.create(app=app, outbound_domain_allowlist=["mirror.invalid"])
            task.terminate(wait=True)
            offline = Sandbox.create(app=app, block_network=True)
            offline.terminate(wait=True)
    if requests != [{"domains": ["mirror.invalid"], "cidrs": []}, {"blocked": True}]:
        raise RuntimeError("unexpected network fields")
    print("one hostname and one outbound block serialized separately, mocked transport")


if __name__ == "__main__":
    check()
