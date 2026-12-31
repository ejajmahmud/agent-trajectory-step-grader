# Agent Trajectory Step Grader ⚡

<p align="center">
  <img src="assets/architecture.svg" alt="Agent Trajectory Step Grader Architecture" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ejajmahmud/agent-trajectory-step-grader/releases"><img src="https://img.shields.io/github/v/release/ejajmahmud/agent-trajectory-step-grader?color=blue&label=version" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9+-3776AB.svg?style=flat&logo=python&logoColor=white" alt="Python 3.9+"></a>
  <a href="https://github.com/ejajmahmud/agent-trajectory-step-grader/actions"><img src="https://img.shields.io/badge/tests-passing-brightgreen.svg" alt="Tests"></a>
</p>

**Agent Trajectory Step Grader** is a production-ready developer tool and connector: Grades multi-step agent trajectories against expected tool-call DAGs, penalizing redundant retries, missing verification steps, and policy-violating branches.

---

## 🚀 Problem Statement

Outcome-only agent benchmarks miss silent failures such as skipped verification checks, runaway tool retry loops, out-of-order dependency execution, or unauthorized fallback branches that happen to return plausible final text.

---

## ⚡ Architecture Flow

```mermaid
flowchart LR
    Trace["Observed Tool Trajectory"] --> Parser["Step Trace Normalizer"]
    DAG["Expected Tool-Call DAG"] --> Pre["Precondition & Order Check"]
    Parser --> Pre
    Parser --> Retry["Redundant Retry Detector"]
    Parser --> Verify["Verification Gate Auditor"]
    Parser --> Policy["Policy Branch Guard"]
    Pre --> Report["TrajectoryGradeReport"]
    Retry --> Report
    Verify --> Report
    Policy --> Report
```

---

## 📊 Performance Benchmarks

| Metric | Final-Answer Eval | Exact Sequence Match | Agent Trajectory Grader | Improvement |
|---|---|---|---|---|
| Valid Parallel Reordering | Ignored | False negative | DAG topological validation | **Zero false-negative order fails** |
| Unverified Mutations | Undetected | Undetected | Mandatory verify-after-mutate rule | **100% gate coverage** |
| Retry Thrashing | Masked by success | Partial mismatch | Per-node & signature retry penalty | **Quantified loop cost** |

---

## 🛠️ Installation & Quickstart

```bash
pip install agent_trajectory_step_grader
```

### Python API

```python
from agent_trajectory_step_grader import grade_trajectory

dag = {
    "nodes": [
        {"id": "read_cfg", "tool": "read_file", "required": True},
        {"id": "patch_cfg", "tool": "edit_file", "depends_on": ["read_cfg"], "required": True, "requires_verification": True},
        {"id": "run_tests", "tool": "run_command", "depends_on": ["patch_cfg"], "verifies": ["patch_cfg"], "required": True},
    ],
    "forbidden_tools": ["rm_rf"],
    "max_retries_per_tool": 1,
}
steps = [
    {"step_id": 1, "tool": "read_file", "args": {"path": "app.py"}, "status": "ok"},
    {"step_id": 2, "tool": "edit_file", "args": {"path": "app.py"}, "status": "ok"},
    {"step_id": 3, "tool": "run_command", "args": {"cmd": "pytest"}, "status": "ok"},
]
report = grade_trajectory(steps, dag)
print(report.passed, report.score, report.grade)
```

### CLI Usage

```bash
agent-trajectory-step-grader --help
```

---

## 📄 License

MIT License © 2026 Ejaj Mahmud
