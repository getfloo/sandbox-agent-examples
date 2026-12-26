"""Exercise the released SDK with an in-memory transport. No hosted requests."""
from importlib.metadata import version
from unittest.mock import patch
from floo_sandbox import Sandbox, carrier


def check():
    if version("floo-sandbox") != "0.7.0":
        raise RuntimeError("use floo-sandbox 0.7.0")
    owned = {"old": "base-v1", "new": "base-v2"}
    tags = {"old": {"class": "blue"}, "new": {"class": "blue"}, "other": {"class": "green"}}
    ended = []

    def reply(kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        if op == "direct":
            return {}, b""
        args, _ = carrier.unpacked(body)
        if op == "list":
            if args.get("app_id") != "lessons":
                raise RuntimeError("missing app filter")
            ids = [key for key, labels in tags.items() if key not in ended
                   and args["tags"].items() <= labels.items()]
            return {"sandboxes": ids}, b""
        if op == "session":
            return {}, b""
        if op == "set_tags":
            tags[args["sandbox_id"]] = args["tags"]
            return {}, b""
        if op == "terminate":
            ended.append(args["sandbox_id"])
            return {"exit_code": 0}, b""
        raise RuntimeError(op)

    def listed(labels=None):
        return {s.object_id: s for s in Sandbox.list(app_id="lessons", tags=labels)}

    env = {"FLOO_API_KEY": "fixture", "FLOO_ORG_ID": "org-fixture",
           "FLOO_API_URL": "http://127.0.0.1:1"}
    with patch.dict("os.environ", env, clear=True), patch.object(carrier, "_asked", reply):
        matching = listed({"class": "blue"})
        if matching.keys() != owned.keys():
            raise RuntimeError("unexpected initial result")
        matching["old"].set_tags({"lesson": "fractions"})
        if listed({"class": "blue"}).keys() != {"new"}:
            raise RuntimeError("expected the original filter to miss the old copy")
        all_handles = listed()
        if all_handles.keys() != {"old", "new", "other"}:
            raise RuntimeError("missing app inventory")
        for machine, image in owned.items():
            if image == "base-v1" and all_handles[machine].terminate(wait=True) != 0:
                raise RuntimeError("missing fixture termination reply")
        if ended != ["old"] or listed().keys() != {"new", "other"}:
            raise RuntimeError("retired the wrong copy")
        print("tag filter missed old | app list found 3 | ended old only | new and other retained")


if __name__ == "__main__":
    check()
