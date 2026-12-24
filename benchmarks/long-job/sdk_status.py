"""Check pinned Python client behavior with no network or credentials."""
from unittest.mock import Mock, patch

from floo_sandbox import Sandbox


def check():
    session = Mock(mounts=[], exit_code=None)
    client = Mock()
    client.session.return_value = session
    # Replace client selection before any SDK lookup. All state is synthetic.
    with patch("floo_sandbox.sandbox.given", return_value=client):
        box = Sandbox.from_id("local-example")
        client.session.assert_called_once_with("local-example")
        session.settle.side_effect = TimeoutError("simulated lost response")
        try:
            box.poll()
        except TimeoutError:
            print("unknown")
        else:
            raise ValueError("expected timeout")
        session.settle.side_effect = None
        if box.poll() is not None:
            raise ValueError("expected unfinished")
        print("unfinished")
        session.exit_code = 0
        if box.poll() != 0:
            raise ValueError("expected zero exit")
        print("exited 0")
        session.terminate.assert_not_called()
        session.resume.assert_not_called()
        session.pause.assert_not_called()


if __name__ == "__main__":
    check()
