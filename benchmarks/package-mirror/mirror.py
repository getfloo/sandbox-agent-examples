"""Inspect a real SDK request offline, then route two synthetic names in memory."""
from contextlib import nullcontext
from hashlib import sha256
from importlib.metadata import version
from unittest.mock import Mock, patch

from floo_sandbox import App, Sandbox, carrier, wire

MIRROR = "mirror.test"
OTHER = "other.test"
PACKAGE = b"synthetic distribution fixture 1.0\n"


def capture(**options):
    """Intercept before transport. The private SDK test seam is version specific."""
    if version("floo-sandbox") not in {"0.5.5", "0.7.0"}:
        raise RuntimeError("use the pinned SDK")
    sent = []

    def fake_answer(path, body, *_args, **_kwargs):
        operation = path.split("/")[-1]
        if operation == "create":
            fields, _ = carrier.unpacked(body)
            sent.append(fields.get("network"))
            data = {"sandbox_id": "sb-test"}
        elif operation == "session":
            data = {}
        else:
            raise AssertionError(operation)
        answer = Mock(status=200)
        answer.read.return_value = carrier.packed(data)
        return nullcontext(answer)

    with (patch("socket.socket.connect", side_effect=AssertionError("network disabled")),
          patch("socket.getaddrinfo", side_effect=AssertionError("DNS disabled")),
          patch.object(carrier.Kept, "answer", side_effect=fake_answer)):
        client = wire.Remote(carrier.floo("synthetic", "https://example.invalid"))
        app = App("fixture", "app-id", client)
        Sandbox.create(app=app, cpu=1, memory=512, **options)
    if len(sent) != 1:
        raise AssertionError("expected one captured request")
    return sent[0]


def simulate(policy, name, calls):
    """A deliberately narrow teaching model. No networking or provider enforcement."""
    if policy != {"cidrs": [], "domains": [MIRROR]}:
        raise ValueError("expected exactly one mock mirror and no address ranges")
    if name not in policy["domains"]:
        raise PermissionError(name)
    calls.append(name)
    return PACKAGE


def replay():
    policy = capture(outbound_domain_allowlist=[MIRROR])
    calls = []
    payload = simulate(policy, MIRROR, calls)
    if sha256(payload).hexdigest() != "689453691fe5da723bef3b69805b6d6c8f641091dfb69c56f328260931093d2a":
        raise AssertionError("unexpected mock package")
    try:
        simulate(policy, OTHER, calls)
    except PermissionError as exc:
        if exc.args != (OTHER,) or calls != [MIRROR]:
            raise AssertionError("unexpected mock request") from exc
    else:
        raise AssertionError("unexpected destination accepted")
    print("PASS SDK request: mirror.test only, no CIDRs")
    print("PASS simulation: mirror.test served once, other.test refused, no network")


if __name__ == "__main__":
    replay()
