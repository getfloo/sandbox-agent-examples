"""Offline observations for floo-sandbox 0.5.5. Never use a live client."""
from contextlib import nullcontext
from importlib.metadata import version
from unittest.mock import Mock, patch

from floo_sandbox import App, Sandbox, carrier, exception, wire


def check():
    if version("floo-sandbox") != "0.5.5":
        raise RuntimeError("use the pinned SDK")
    # The transport and decoding helper are private test seams, not app APIs.
    with patch.object(carrier.Kept, "answer") as answer:
        client = wire.Remote(carrier.floo("synthetic", "https://example.invalid"))
        app = App("fixture", "app-id", client)
        response = Mock(status=429, headers={"Retry-After": "3"})
        response.read.return_value = b"too many requests"
        answer.return_value = nullcontext(response)
        try:
            Sandbox.create(app=app, name="batch-7-job-4", cpu=1, memory=512)
        except exception.Error as exc:
            assert type(exc) is exception.Error and "429" in str(exc)
            assert not hasattr(exc, "retry_after") and not hasattr(exc, "headers")
        else:
            raise AssertionError("expected an HTTP error")
        assert answer.call_count == 1
        print("429: Error, one request, no retry_after or headers attribute")

        calls = []

        def respond(path, body, *_args, **_kwargs):
            call = path.split("/")[-1]
            fields, _ = carrier.unpacked(body)
            calls.append(call)
            if call == "create":
                assert fields["name"] == "batch-7-job-4"
                raise TimeoutError("lost reply")
            if call == "named":
                assert fields["name"] == "batch-7-job-4"
            result = {"app": {"app_id": "app-id"},
                      "named": {"sandbox_id": "sb-existing"}, "session": {}}[call]
            reply = Mock(status=200)
            reply.read.return_value = carrier.packed(result)
            return nullcontext(reply)

        answer.side_effect = respond
        try:
            Sandbox.create(app=app, name="batch-7-job-4", tags={"batch": "7"})
        except exception.ConnectionError:
            pass
        else:
            raise AssertionError("expected a lost reply")
        box = Sandbox.from_name("fixture", "batch-7-job-4", client=client)
        assert box.object_id == "sb-existing"
        assert calls == ["create", "app", "named", "session"], calls
        print("lost reply: ConnectionError, existing ID recovered, no second create or tag write")

        exhausted = {"error": {"raised": "ResourceExhaustedError", "message": "at capacity"}}
        refused = Mock(status=200)
        refused.read.return_value = carrier.packed(exhausted)
        answer.side_effect = None
        answer.return_value = nullcontext(refused)
        answer.reset_mock()
        try:
            box.exec("python3", "-c", "print(42)")
        except exception.ResourceExhaustedError:
            assert answer.call_count == 1
            print("command: ResourceExhaustedError, one request")
        else:
            raise AssertionError("expected capacity refusal")


if __name__ == "__main__":
    with patch("socket.socket.connect", side_effect=AssertionError("network disabled")):
        check()
