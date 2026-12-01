"""Unit 17 — Repeatable EAICS Release Verification Runner.

Runs clean-SQLite backend regression + Unit 10-17 test suites, frontend Vite
production build, and frontend workspace/accessibility test suite.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

BACKEND_TESTS = [
    "tests/test_agent_graph.py",
    "tests/test_customer_complaints.py",
    "tests/test_sla_outbox.py",
    "tests/test_unit10_approvals.py",
    "tests/test_unit11_knowledge_lifecycle.py",
    "tests/test_unit12_qa_workspace.py",
    "tests/test_unit13_management_metrics.py",
    "tests/test_unit14_admin_audit.py",
    "tests/test_unit15_durable_workers.py",
    "tests/test_unit16_startup_observability.py",
    "tests/test_unit17_e2e_release.py",
]


def _run(cmd: list[str], env: dict[str, str] | None = None) -> int:
    print(f"\n>>> {' '.join(cmd)}", flush=True)
    return subprocess.call(cmd, env=env)


def main() -> int:
    tmp_db = pathlib.Path("_release_verify.db")
    if tmp_db.exists():
        tmp_db.unlink()

    env = dict(os.environ)
    env["DATABASE_URL"] = f"sqlite:///./{tmp_db.name}"

    try:
        rc = _run([sys.executable, "-m", "pytest", *BACKEND_TESTS, "-v"], env=env)
        if rc != 0:
            return rc
    finally:
        if tmp_db.exists():
            tmp_db.unlink()

    npm = "npm.cmd" if os.name == "nt" else "npm"
    rc = _run([npm, "--prefix", "web-workspace", "run", "build"])
    if rc != 0:
        return rc
    rc = _run([npm, "--prefix", "web-workspace", "run", "test:workspace"])
    if rc != 0:
        return rc

    print("\n=== ALL EAICS RELEASE VERIFICATION CHECKS PASSED ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
