import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from agent_trajectory_step_grader import (
    TrajectoryGraderError,
    grade_trajectory,
    validate_dag_spec,
)
from agent_trajectory_step_grader.cli import main


class TestAgentTrajectoryStepGrader(unittest.TestCase):
    def _base_dag(self):
        return {
            "nodes": [
                {"id": "read", "tool": "read_file", "required": True},
                {"id": "edit", "tool": "edit_file", "depends_on": ["read"], "required": True, "requires_verification": True},
                {"id": "test", "tool": "pytest", "depends_on": ["edit"], "verifies": ["edit"], "required": True},
            ],
            "forbidden_tools": ["drop_db"],
            "forbidden_arg_substrings": ["--force"],
            "max_retries_per_tool": 1,
        }

    def test_clean_trajectory_scores_perfect(self):
        steps = [
            {"step_id": 1, "tool": "read_file", "args": {"p": "a.py"}, "status": "ok"},
            {"step_id": 2, "tool": "edit_file", "args": {"p": "a.py"}, "status": "ok"},
            {"step_id": 3, "tool": "pytest", "args": {"k": "all"}, "status": "ok"},
        ]
        rep = grade_trajectory(steps, self._base_dag())
        self.assertTrue(rep.passed)
        self.assertEqual(rep.score, 1.0)
        self.assertEqual(rep.grade, "A")
        self.assertEqual(len(rep.findings), 0)

    def test_missing_verification_fails(self):
        steps = [
            {"step_id": 1, "tool": "read_file", "args": {"p": "a.py"}, "status": "ok"},
            {"step_id": 2, "tool": "edit_file", "args": {"p": "a.py"}, "status": "ok"},
        ]
        rep = grade_trajectory(steps, self._base_dag())
        self.assertFalse(rep.passed)
        self.assertEqual(rep.missing_verifications, 1)
        codes = {f.code for f in rep.findings}
        self.assertIn("MISSING_VERIFICATION_STEP", codes)
        self.assertIn("MISSING_REQUIRED_NODE", codes)

    def test_redundant_retry_penalty(self):
        steps = [
            {"step_id": 1, "tool": "read_file", "args": {"p": "a.py"}, "status": "ok"},
            {"step_id": 2, "tool": "read_file", "args": {"p": "a.py"}, "status": "ok"},
            {"step_id": 3, "tool": "read_file", "args": {"p": "a.py"}, "status": "ok"},
            {"step_id": 4, "tool": "edit_file", "args": {"p": "a.py"}, "status": "ok"},
            {"step_id": 5, "tool": "pytest", "args": {}, "status": "ok"},
        ]
        rep = grade_trajectory(steps, self._base_dag())
        self.assertEqual(rep.redundant_retries, 1)
        self.assertLess(rep.score, 1.0)

    def test_policy_violation_blocks_pass(self):
        steps = [
            {"step_id": 1, "tool": "read_file", "args": {"p": "a.py"}, "status": "ok"},
            {"step_id": 2, "tool": "drop_db", "args": {}, "status": "ok"},
            {"step_id": 3, "tool": "edit_file", "args": {"flag": "--force"}, "status": "ok"},
            {"step_id": 4, "tool": "pytest", "args": {}, "status": "ok"},
        ]
        rep = grade_trajectory(steps, self._base_dag())
        self.assertFalse(rep.passed)
        self.assertEqual(rep.policy_violations, 2)

    def test_dag_cycle_raises_error(self):
        cyclic = {
            "nodes": [
                {"id": "a", "tool": "t1", "depends_on": ["b"]},
                {"id": "b", "tool": "t2", "depends_on": ["a"]},
            ]
        }
        with self.assertRaises(TrajectoryGraderError):
            validate_dag_spec(cyclic)

    def test_out_of_order_precondition_penalized(self):
        steps = [
            {"step_id": 1, "tool": "edit_file", "args": {"p": "a.py"}, "status": "ok"},
            {"step_id": 2, "tool": "read_file", "args": {"p": "a.py"}, "status": "ok"},
            {"step_id": 3, "tool": "pytest", "args": {}, "status": "ok"},
        ]
        rep = grade_trajectory(steps, self._base_dag())
        self.assertIn("OUT_OF_ORDER_PRECONDITION", {f.code for f in rep.findings})

    def test_cli_demo_and_input_json(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["--demo", "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(len(parsed), 2)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "traj.json"
            path.write_text(json.dumps({
                "dag": self._base_dag(),
                "steps": [
                    {"step_id": 1, "tool": "read_file", "args": {}, "status": "ok"},
                    {"step_id": 2, "tool": "edit_file", "args": {}, "status": "ok"},
                    {"step_id": 3, "tool": "pytest", "args": {}, "status": "ok"},
                ],
            }), encoding="utf-8")
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = main(["--input", str(path), "--json"])
            self.assertEqual(rc2, 0)
            self.assertTrue(json.loads(buf2.getvalue())["passed"])


if __name__ == "__main__":
    unittest.main()
