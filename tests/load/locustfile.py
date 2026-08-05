"""SPEC §23.8 load test target: 50 repos, 10 concurrent PR reviews.

Exercises the real `/webhooks/github` ingestion path end-to-end (HMAC
signature verification, repository lookup, the `(repository_id,
pr_number, head_sha)` idempotency check, and review-row creation +
arq job enqueue) against the 50 repositories `seed_repositories.py`
seeds beforehand — not just signature-verification overhead, since
SPEC's scale target is about review-trigger throughput, not header
parsing.

Run:
    uv run python tests/load/seed_repositories.py
    uv run locust -f tests/load/locustfile.py --headless \
        -u 10 -r 2 --run-time 5m --host http://localhost:8000
"""

import hashlib
import hmac
import json
import random
import uuid

from locust import HttpUser, between, task

from tests.load.seed_repositories import OWNER, REPO_COUNT, repo_name

# Matches this sandbox's `.env` CRA_GITHUB__WEBHOOK_SECRET — a load test
# against a real deployment would read this from its own environment,
# not hardcode it.
WEBHOOK_SECRET = "changeme"

# Bumped by every request across every simulated user so `pr_number` is
# always fresh — reusing one would hit the idempotency short-circuit
# (`find_by_pr_head_sha`) and return early without creating a review,
# which would understate real review-creation load.
_pr_counter = uuid.uuid1().int % 100_000


def _next_pr_number() -> int:
    global _pr_counter
    _pr_counter += 1
    return _pr_counter


class ReviewTriggerUser(HttpUser):
    wait_time = between(1, 3)

    @task
    def trigger_review(self) -> None:
        repo_index = random.randrange(REPO_COUNT)
        pr_number = _next_pr_number()
        head_sha = uuid.uuid4().hex

        payload = json.dumps(
            {
                "action": "opened",
                "repository": {
                    "owner": {"login": OWNER},
                    "name": repo_name(repo_index),
                },
                "pull_request": {
                    "number": pr_number,
                    "head": {"sha": head_sha, "ref": f"feature/pr-{pr_number}"},
                },
            }
        ).encode()
        signature = (
            "sha256="
            + hmac.new(WEBHOOK_SECRET.encode(), payload, hashlib.sha256).hexdigest()
        )
        self.client.post(
            "/webhooks/github",
            data=payload,
            headers={
                "X-Hub-Signature-256": signature,
                "X-GitHub-Event": "pull_request",
                "X-GitHub-Delivery": str(uuid.uuid4()),
                "Content-Type": "application/json",
            },
        )
