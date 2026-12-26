"""Two independent offline checks. No hosted service, real tokens or network."""
from dataclasses import dataclass, replace
from importlib.metadata import version
import json
import os
import unittest
from unittest.mock import Mock, patch

from floo_sandbox import App, Sandbox, Secret, carrier

HOST = "reports.example.test"
NAME = "REPORTS_KEY"
FAKE_KEY = "synthetic-only-for-this-test"


def capture(secret):
    """Inspect the SDK request in memory before it reaches HTTP."""
    seen = []

    def reply(kept, path, body, headers, *, waits):
        op = path.split("/")[-1]
        if op in ("direct", "session"):
            return {}, b""
        if op == "app":
            return {"app_id": "fixture"}, b""
        args, data = carrier.unpacked(body)
        if op == "create" and not data:
            seen.append(args)
            return {"sandbox_id": "local"}, b""
        if op == "terminate" and args == {"sandbox_id": "local"}:
            seen.append("ended")
            return {"exit_code": 0}, b""
        raise AssertionError("unexpected SDK operation")

    env = {"FLOO_API_KEY": "fixture", "FLOO_ORG_ID": "fixture",
           "FLOO_API_URL": "http://127.0.0.1:1"}
    with patch.dict(os.environ, env, clear=True), patch.object(carrier, "_asked", reply), \
            patch("socket.socket.connect", side_effect=AssertionError("offline")):
        sb = Sandbox.create(app=App.lookup("fixture"), timeout=120,
                            secrets=[secret], outbound_domain_allowlist=[HOST])
        sb.terminate(wait=True)
    request, end = seen
    if end != "ended":
        raise AssertionError("missing cleanup")
    return request


class SDK(unittest.TestCase):
    def test_named_reference(self):
        body = capture(Secret.from_name(NAME))
        self.assertEqual(body["network"], {"domains": [HOST], "cidrs": []})
        self.assertEqual(body["secrets"], [{"name": NAME, "environment_name": None}])
        self.assertNotIn("env", body)
        self.assertFalse(FAKE_KEY in json.dumps(body))

    def test_literal_is_guest_environment(self):
        body = capture(Secret.from_dict({NAME: FAKE_KEY}))
        self.assertTrue(body["env"].get(NAME) == FAKE_KEY)
        self.assertNotIn("secrets", body)


@dataclass(frozen=True)
class Grant:
    job: str
    owner: str
    report: str
    expires: int
    revision: int = 1  # Increment on every grant change, including renewal.
    revoked: bool = False


def read_report(grant, principal, current, request, reports, audit):
    """App code. Only request comes from the guest. The app owns its API client."""
    def authorize():
        live, now = current()
        if live != grant or principal != grant.owner or grant.revoked or now >= grant.expires:
            raise PermissionError("request denied")

    event = {"job": grant.job, "policy": "report.read", "decision": "deny"}
    try:
        authorize()
        if request != {"operation": "report.read", "report": grant.report}:
            raise PermissionError("request denied")
        event["decision"] = "failed"
        # The trusted client accepts a report ID only, never a URL or arbitrary method.
        try:
            row = reports.fetch(grant.report)
        except TimeoutError:
            raise RuntimeError("report unavailable") from None
        if (row.get("report") != grant.report or row.get("owner") != grant.owner
                or type(row.get("cents")) is not int):
            raise ValueError("bad report")
        # Authorize delivery separately. A network read can outlive its grant.
        event["decision"] = "deny"
        authorize()
        event["decision"] = "allow"
        return {"cents": row["cents"]}
    finally:
        audit.append(event)


class AppPolicy(unittest.TestCase):
    def setUp(self):
        self.grant = Grant("job-7", "team-a", "R7", expires=120)
        self.request = {"operation": "report.read", "report": "R7"}
        self.audit = []
        self.reports = Mock()
        self.reports.fetch.return_value = {
            "report": "R7", "owner": "team-a", "cents": 200, "private": "hidden"
        }

    def call(self, principal="team-a", now=10):
        return read_report(self.grant, principal, lambda: (self.grant, now),
                           self.request, self.reports, self.audit)

    def test_old_queued_read_after_renewal(self):
        queued = self.grant
        self.grant = replace(queued, revision=2)
        with self.assertRaises(PermissionError):
            read_report(queued, "team-a", lambda: (self.grant, 10), self.request,
                        self.reports, self.audit)
        self.reports.fetch.assert_not_called()
        self.check_event("deny")
        self.assertEqual(self.call(), {"cents": 200})

    def check_late_read(self, latest):
        current = Mock(side_effect=[(self.grant, 119), latest])
        with self.assertRaises(PermissionError):
            read_report(self.grant, "team-a", current, self.request, self.reports, self.audit)
        self.reports.fetch.assert_called_once_with("R7")
        self.check_event("deny")

    def test_expiry_during_read(self):
        self.check_late_read((self.grant, 120))

    def test_revoked_during_read(self):
        self.check_late_read((replace(self.grant, revoked=True, revision=2), 119))

    def test_reissued_same_scope_during_read(self):
        self.check_late_read((replace(self.grant, revision=3), 119))

    def check_event(self, decision):
        self.assertEqual(self.audit, [
            {"job": "job-7", "policy": "report.read", "decision": decision}
        ])

    def deny(self, **kwargs):
        with self.assertRaises(PermissionError):
            self.call(**kwargs)
        self.reports.fetch.assert_not_called()
        self.check_event("deny")

    def test_only_approved_fields(self):
        self.assertEqual(self.call(), {"cents": 200})
        self.reports.fetch.assert_called_once_with("R7")
        self.check_event("allow")
        print(json.dumps(self.audit[0], sort_keys=True))

    def test_write_on_same_service(self):
        self.request["operation"] = "report.update"
        self.deny()
        print(json.dumps(self.audit[0], sort_keys=True))

    def test_other_report(self):
        self.request["report"] = "R8"
        self.deny()

    def test_unexpected_field_is_never_forwarded_or_logged(self):
        self.request["extra"] = FAKE_KEY
        self.deny()

    def test_wrong_owner(self):
        self.deny(principal="team-b")

    def test_expiry(self):
        self.deny(now=120)

    def test_revoked(self):
        self.grant = replace(self.grant, revoked=True)
        self.deny()

    def test_wrong_upstream_owner(self):
        self.reports.fetch.return_value["owner"] = "team-b"
        with self.assertRaises(ValueError):
            self.call()
        self.check_event("failed")

    def test_no_error_body_in_audit(self):
        self.reports.fetch.side_effect = TimeoutError("private diagnostic")
        with self.assertRaisesRegex(RuntimeError, "^report unavailable$"):
            self.call()
        self.check_event("failed")


if __name__ == "__main__":
    if version("floo-sandbox") != "0.7.0":
        raise SystemExit("use floo-sandbox==0.7.0")
    unittest.main(verbosity=2)
