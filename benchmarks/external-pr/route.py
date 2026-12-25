"""A team's routing policy evaluated on synthetic records, never a GitHub control."""
from dataclasses import dataclass, replace
from unittest.mock import Mock
import unittest


@dataclass(frozen=True)
class Attempt:
    event: str
    revision: str
    approved_revision: str
    fork: bool
    protected_main: bool = False
    permissions: tuple = ("contents:read",)
    secrets: bool = False
    shared_release_cache: bool = False
    privileged_environment: bool = False


def decide(job):
    """Assume a trusted controller supplies all fields, including effective permissions."""
    if not job.revision or job.revision != job.approved_revision:
        return "deny"
    if (job.permissions != ("contents:read",) or job.secrets or job.shared_release_cache
            or job.privileged_environment):
        return "deny"
    if job.event == "pull_request" and job.fork and not job.protected_main:
        return "isolated-pr"
    if job.event == "push" and job.protected_main and not job.fork:
        return "trusted-ci"
    return "deny"


def dispatch(job, isolated, trusted):
    route = decide(job)
    if route == "isolated-pr":
        isolated(job.revision)
    elif route == "trusted-ci":
        trusted(job.revision)
    return route


class Routing(unittest.TestCase):
    def setUp(self):
        self.fork = Attempt("pull_request", "rev-a", "rev-a", True)
        self.pr, self.ci = Mock(), Mock()

    def reject(self, **changes):
        job = replace(self.fork, **changes)
        self.assertEqual(dispatch(job, self.pr, self.ci), "deny")
        self.pr.assert_not_called()
        self.ci.assert_not_called()

    def test_reviewed_fork_only_uses_isolated_route(self):
        self.assertEqual(dispatch(self.fork, self.pr, self.ci), "isolated-pr")
        self.pr.assert_called_once_with("rev-a")
        self.ci.assert_not_called()

    def test_new_push_needs_fresh_review(self):
        self.reject(revision="rev-b")

    def test_no_approval(self):
        self.reject(approved_revision="")

    def test_target_event(self):
        self.reject(event="pull_request_target")

    def test_write_grant(self):
        self.reject(permissions=("contents:write",))

    def test_identity_grant(self):
        self.reject(permissions=("contents:read", "id-token:write"))

    def test_secret(self):
        self.reject(secrets=True)

    def test_release_cache(self):
        self.reject(shared_release_cache=True)

    def test_environment(self):
        self.reject(privileged_environment=True)

    def test_same_repository_is_not_enough(self):
        self.reject(event="push", fork=False)

    def test_reviewed_protected_push_only_uses_trusted_route(self):
        job = Attempt("push", "merge-c", "merge-c", False, protected_main=True)
        self.assertEqual(dispatch(job, self.pr, self.ci), "trusted-ci")
        self.ci.assert_called_once_with("merge-c")
        self.pr.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
