"""Multi-step agent trajectory DAG grader and penalty auditor."""
from .core import (
    ExpectedDagNode,
    TrajectoryFinding,
    TrajectoryGradeReport,
    TrajectoryGraderError,
    TrajectoryStep,
    grade_trajectory,
    validate_dag_spec,
)

__version__ = "0.1.0"
__all__ = [
    "ExpectedDagNode",
    "TrajectoryFinding",
    "TrajectoryGradeReport",
    "TrajectoryGraderError",
    "TrajectoryStep",
    "grade_trajectory",
    "validate_dag_spec",
]
