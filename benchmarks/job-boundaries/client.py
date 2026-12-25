"""Check client arguments and two synthetic port policies without network requests."""
from importlib.metadata import version
import os
from unittest.mock import Mock, patch
from floo_sandbox import App, Sandbox, carrier
from floo_sandbox.container_process import ContainerProcess

PORTS = {3000: "app.invalid", 8000: "admin.invalid"}


def reply(kept, path, body, headers, *, waits):
    op = path.split("/")[-1]
    if op == "direct":
        return {}, b""
    args, data = carrier.unpacked(body)
    if op == "app":
        return {"app_id": "fixture"}, b""
    if op == "create":
        if sorted(args["ports"]) != sorted(PORTS):
            raise RuntimeError("wrong ports")
        return {"sandbox_id": "fixture"}, b""
    if op == "session":
        return {}, b""
    if op == "tunnels":
        return {"tunnels": {str(k): {"host": v, "port": 443} for k, v in PORTS.items()}}, b""
    if op == "terminate":
        return {"exit_code": 0}, b""
    raise RuntimeError(op)


def authorize(port, role):
    if role is None:
        return 401
    if role == "admin" or (role == "reader" and port == 3000):
        return 200
    return 403


def main():
    if version("floo-sandbox") != "0.7.0":
        raise RuntimeError("use floo-sandbox 0.7.0")
    with patch.dict(os.environ, {"FLOO_API_KEY": "fixture", "FLOO_ORG_ID": "org-fixture",
                                 "FLOO_API_URL": "http://127.0.0.1:1"}, clear=True):
        with patch.object(carrier, "_asked", reply):
            app = App.lookup("fixture", create_if_missing=False)
            sb = Sandbox.create(app=app, encrypted_ports=[3000, 8000])
            try:
                urls = {p: t.url for p, t in sb.tunnels().items()}
                if urls != {p: "https://" + host for p, host in PORTS.items()}:
                    raise RuntimeError("unexpected addresses")
            finally:
                sb.terminate(wait=True)
    for role, expected in [(None, [401, 401]), ("reader", [200, 403]), ("admin", [200, 200])]:
        if [authorize(port, role) for port in PORTS] != expected:
            raise RuntimeError("wrong role")
    process = Mock()
    process.wait.return_value = False
    command = ContainerProcess(process, pty=True)
    command._experimental_resize_pty(32, 110)
    command.stdin.write(b"\x03")
    command.stdin.drain()
    process.resize.assert_called_once_with(32, 110)
    process.write.assert_called_once_with(b"\x03")
    print("mock: two HTTPS URLs, six app policy decisions, resize and Ctrl+C sent")


if __name__ == "__main__":
    main()
