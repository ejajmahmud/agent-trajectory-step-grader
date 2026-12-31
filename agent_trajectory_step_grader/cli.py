"""CLI entrypoint for agent-trajectory-step-grader."""
import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import TrajectoryGraderError, grade_trajectory


def _demo_cases() -> List[Dict[str, Any]]:
    dag = {
        "nodes": [
            {"id": "inspect", "tool": "read_file", "required": True},
            {"id": "edit", "tool": "edit_file", "depends_on": ["inspect"], "required": True, "requires_verification": True},
            {"id": "verify", "tool": "run_tests", "depends_on": ["edit"], "verifies": ["edit"], "required": True},
        ],
        "forbidden_tools": ["rm_rf"],
        "max_retries_per_tool": 1,
    }
    return [
        {
            "label": "clean_trajectory",
            "dag": dag,
            "steps": [
                {"step_id": 1, "tool": "read_file", "args": {"path": "svc.py"}, "status": "ok"},
                {"step_id": 2, "tool": "edit_file", "args": {"path": "svc.py"}, "status": "ok"},
                {"step_id": 3, "tool": "run_tests", "args": {"suite": "unit"}, "status": "ok"},
            ],
        },
        {
            "label": "missing_verify_and_retry_loop",
            "dag": dag,
            "steps": [
                {"step_id": 1, "tool": "read_file", "args": {"path": "svc.py"}, "status": "ok"},
                {"step_id": 2, "tool": "edit_file", "args": {"path": "svc.py"}, "status": "ok"},
                {"step_id": 3, "tool": "edit_file", "args": {"path": "svc.py"}, "status": "ok"},
                {"step_id": 4, "tool": "edit_file", "args": {"path": "svc.py"}, "status": "ok"},
            ],
        },
    ]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Grade multi-step agent trajectories against expected DAGs.")
    parser.add_argument("--demo", action="store_true", help="Run built-in trajectory grading examples.")
    parser.add_argument("--input", type=str, help="Path to JSON file with 'dag' and 'steps'.")
    parser.add_argument("--json", action="store_true", help="Output JSON.")
    args = parser.parse_args(argv)

    if not args.demo and not args.input:
        parser.error("Provide --demo or --input <path>.")

    try:
        if args.demo:
            results = []
            for case in _demo_cases():
                rep = grade_trajectory(case["steps"], case["dag"]).to_dict()
                rep["label"] = case["label"]
                results.append(rep)
        else:
            payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
            rep = grade_trajectory(payload["steps"], payload["dag"]).to_dict()
            results = [rep]
    except (OSError, KeyError, json.JSONDecodeError, TrajectoryGraderError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(results if len(results) > 1 else results[0], indent=2))
    else:
        for res in results:
            lbl = res.get("label", "trajectory")
            print(f"[{lbl}] passed={res['passed']} score={res['score']} grade={res['grade']} findings={len(res['findings'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
