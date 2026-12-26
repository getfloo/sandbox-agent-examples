"""Check client arguments and two synthetic port policies without network requests."""
from importlib.metadata import version
import os
from unittest.mock import Mock, patch
from floo_sandbox import App, Sandbox, carrier
from floo_sandbox.container_process import ContainerProcess
from floo_sandbox.exception import InvalidError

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
            for ports in ([3000, 3000], [0], [65536], list(range(3000, 3009))):
                try:
                    Sandbox.create(app=app, encrypted_ports=ports)
                except InvalidError as error:
                    if "encrypted_ports" not in str(error):
                        raise
                else:
                    raise RuntimeError("invalid port list accepted")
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
    for rows, cols in ((0, 80), (24, 65536), (1.5, 80), (True, 80)):
        try:
            command._experimental_resize_pty(rows, cols)
        except InvalidError:
            pass
        else:
            raise RuntimeError("invalid dimensions accepted")
    process.resize.assert_not_called()
    command._experimental_resize_pty(32, 110)
    command.stdin.write(b"\x03")
    command.stdin.drain()
    command._experimental_resize_pty(40, 132)
    process.wait.return_value = True
    command._experimental_resize_pty(24, 80)
    try:
        ContainerProcess(process, pty=False)._experimental_resize_pty(24, 80)
    except InvalidError:
        pass
    else:
        raise RuntimeError("non-terminal accepted resize")
    if [call.args for call in process.resize.call_args_list] != [(32, 110), (40, 132)]:
        raise RuntimeError("unexpected resize requests")
    process.write.assert_called_once_with(b"\x03")
    print("mock: four invalid port lists and four invalid resize requests rejected")
    print("mock: two HTTPS URLs, six app policy decisions, two live resizes, ended skipped, non-PTY rejected, Ctrl+C sent")


if __name__ == "__main__":
    main()
