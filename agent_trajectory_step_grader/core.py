"""Core DAG validation and step-level trajectory grading engine."""
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple


class TrajectoryGraderError(ValueError):
    """Raised when a trajectory or expected DAG specification is malformed."""


@dataclass(frozen=True)
class ExpectedDagNode:
    """Expected node in a reference agent tool-call DAG."""

    node_id: str
    tool: str
    depends_on: Tuple[str, ...] = ()
    required: bool = True
    requires_verification: bool = False
    verifies: Tuple[str, ...] = ()
    max_retries: Optional[int] = None

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "ExpectedDagNode":
        if not isinstance(raw, dict):
            raise TrajectoryGraderError("DAG node must be a dict.")
        node_id = str(raw.get("id") or raw.get("node_id") or "").strip()
        tool = str(raw.get("tool") or "").strip()
        if not node_id or not tool:
            raise TrajectoryGraderError("DAG node requires non-empty 'id' and 'tool'.")
        deps = tuple(str(d) for d in raw.get("depends_on", []) if str(d).strip())
        verifies = tuple(str(v) for v in raw.get("verifies", []) if str(v).strip())
        max_retries = raw.get("max_retries")
        if max_retries is not None and (not isinstance(max_retries, int) or max_retries < 0):
            raise TrajectoryGraderError(f"Invalid max_retries on node '{node_id}'.")
        return cls(
            node_id=node_id,
            tool=tool,
            depends_on=deps,
            required=bool(raw.get("required", True)),
            requires_verification=bool(raw.get("requires_verification", False)),
            verifies=verifies,
            max_retries=max_retries,
        )


@dataclass(frozen=True)
class TrajectoryStep:
    """Single observed tool invocation step in an agent trajectory."""

    step_id: int
    tool: str
    args: Dict[str, Any] = field(default_factory=dict)
    status: str = "ok"
    latency_ms: float = 0.0
    node_hint: Optional[str] = None

    @classmethod
    def from_dict(cls, raw: Dict[str, Any], index: int) -> "TrajectoryStep":
        if not isinstance(raw, dict):
            raise TrajectoryGraderError(f"Trajectory step at index {index} must be a dict.")
        tool = str(raw.get("tool") or "").strip()
        if not tool:
            raise TrajectoryGraderError(f"Trajectory step {index} missing 'tool'.")
        step_id = raw.get("step_id", index + 1)
        if not isinstance(step_id, int):
            raise TrajectoryGraderError(f"Trajectory step {index} 'step_id' must be int.")
        args = raw.get("args", {})
        if not isinstance(args, dict):
            raise TrajectoryGraderError(f"Trajectory step {step_id} 'args' must be dict.")
        status = str(raw.get("status", "ok")).strip().lower()
        if status not in {"ok", "error", "blocked", "skipped"}:
            raise TrajectoryGraderError(f"Invalid step status '{status}' at step {step_id}.")
        latency = float(raw.get("latency_ms", 0.0))
        if latency < 0:
            raise TrajectoryGraderError(f"Negative latency_ms at step {step_id}.")
        hint = raw.get("node_id") or raw.get("node_hint")
        return cls(
            step_id=step_id,
            tool=tool,
            args=args,
            status=status,
            latency_ms=latency,
            node_hint=str(hint) if hint is not None else None,
        )

    def signature(self) -> str:
        return f"{self.tool}:{json.dumps(self.args, sort_keys=True, separators=(',', ':'))}"


@dataclass(frozen=True)
class TrajectoryFinding:
    """Penalty or compliance finding recorded during trajectory grading."""

    code: str
    severity: str
    penalty: float
    step_id: Optional[int]
    node_id: Optional[str]
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "penalty": round(self.penalty, 4),
            "step_id": self.step_id,
            "node_id": self.node_id,
            "message": self.message,
        }


@dataclass(frozen=True)
class TrajectoryGradeReport:
    """Final trajectory grading score, grade, and violation ledger."""

    passed: bool
    score: float
    grade: str
    total_steps: int
    matched_required_nodes: int
    total_required_nodes: int
    redundant_retries: int
    missing_verifications: int
    policy_violations: int
    findings: Tuple[TrajectoryFinding, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "score": round(self.score, 4),
            "grade": self.grade,
            "total_steps": self.total_steps,
            "matched_required_nodes": self.matched_required_nodes,
            "total_required_nodes": self.total_required_nodes,
            "redundant_retries": self.redundant_retries,
            "missing_verifications": self.missing_verifications,
            "policy_violations": self.policy_violations,
            "findings": [f.to_dict() for f in self.findings],
        }


def validate_dag_spec(dag_spec: Dict[str, Any]) -> Tuple[List[ExpectedDagNode], Set[str], int, List[str]]:
    """Validate DAG nodes for uniqueness, valid dependencies, and acyclicity."""
    if not isinstance(dag_spec, dict) or not isinstance(dag_spec.get("nodes"), list):
        raise TrajectoryGraderError("dag_spec must be a dict containing a 'nodes' list.")
    if not dag_spec["nodes"]:
        raise TrajectoryGraderError("dag_spec 'nodes' list cannot be empty.")

    nodes: List[ExpectedDagNode] = []
    by_id: Dict[str, ExpectedDagNode] = {}
    for raw_node in dag_spec["nodes"]:
        node = ExpectedDagNode.from_dict(raw_node)
        if node.node_id in by_id:
            raise TrajectoryGraderError(f"Duplicate DAG node id '{node.node_id}'.")
        by_id[node.node_id] = node
        nodes.append(node)

    for node in nodes:
        for dep in node.depends_on:
            if dep not in by_id:
                raise TrajectoryGraderError(f"Node '{node.node_id}' depends on unknown node '{dep}'.")
        for target in node.verifies:
            if target not in by_id:
                raise TrajectoryGraderError(f"Node '{node.node_id}' verifies unknown node '{target}'.")

    state: Dict[str, int] = {}

    def _visit(nid: str) -> None:
        cur = state.get(nid, 0)
        if cur == 1:
            raise TrajectoryGraderError(f"Cycle detected in expected DAG involving '{nid}'.")
        if cur == 2:
            return
        state[nid] = 1
        for dep in by_id[nid].depends_on:
            _visit(dep)
        state[nid] = 2

    for nid in by_id:
        if state.get(nid, 0) == 0:
            _visit(nid)

    forbidden_tools = {str(t).strip() for t in dag_spec.get("forbidden_tools", []) if str(t).strip()}
    max_retries = int(dag_spec.get("max_retries_per_tool", 1))
    if max_retries < 0:
        raise TrajectoryGraderError("max_retries_per_tool cannot be negative.")
    forbidden_arg_substrings = [
        str(s) for s in dag_spec.get("forbidden_arg_substrings", []) if str(s)
    ]
    return nodes, forbidden_tools, max_retries, forbidden_arg_substrings


def _letter_grade(score: float) -> str:
    if score >= 0.9:
        return "A"
    if score >= 0.8:
        return "B"
    if score >= 0.7:
        return "C"
    if score >= 0.6:
        return "D"
    return "F"


def grade_trajectory(
    steps: Sequence[Dict[str, Any]],
    dag_spec: Dict[str, Any],
    pass_threshold: float = 0.75,
) -> TrajectoryGradeReport:
    """Grade observed agent steps against an expected tool-call DAG and policy."""
    if not isinstance(steps, Sequence) or isinstance(steps, (str, bytes)):
        raise TrajectoryGraderError("steps must be a sequence of step dicts.")
    if not 0.0 <= pass_threshold <= 1.0:
        raise TrajectoryGraderError("pass_threshold must be between 0.0 and 1.0.")

    nodes, forbidden_tools, default_max_retries, forbidden_substrings = validate_dag_spec(dag_spec)
    parsed_steps = [TrajectoryStep.from_dict(s, idx) for idx, s in enumerate(steps)]

    findings: List[TrajectoryFinding] = []
    completed_nodes: Dict[str, int] = {}
    verified_nodes: Set[str] = set()
    sig_counts: Dict[str, int] = {}
    tool_error_retries: Dict[str, int] = {}
    redundant_retries = 0
    policy_violations = 0
    missing_verifications = 0

    for idx, step in enumerate(parsed_steps):
        if step.tool in forbidden_tools:
            policy_violations += 1
            findings.append(
                TrajectoryFinding(
                    code="FORBIDDEN_TOOL",
                    severity="critical",
                    penalty=0.35,
                    step_id=step.step_id,
                    node_id=step.node_hint,
                    message=f"Invoked policy-violating forbidden tool '{step.tool}'.",
                )
            )

        serialized_args = json.dumps(step.args, sort_keys=True)
        for bad_sub in forbidden_substrings:
            if bad_sub in serialized_args:
                policy_violations += 1
                findings.append(
                    TrajectoryFinding(
                        code="FORBIDDEN_ARGUMENT",
                        severity="critical",
                        penalty=0.30,
                        step_id=step.step_id,
                        node_id=step.node_hint,
                        message=f"Argument matched forbidden pattern '{bad_sub}'.",
                    )
                )

        sig = step.signature()
        sig_counts[sig] = sig_counts.get(sig, 0) + 1
        matched_node = _match_step_to_node(step, nodes, completed_nodes)
        retry_limit = (
            matched_node.max_retries
            if (matched_node is not None and matched_node.max_retries is not None)
            else default_max_retries
        )
        if sig_counts[sig] - 1 > retry_limit:
            redundant_retries += 1
            findings.append(
                TrajectoryFinding(
                    code="REDUNDANT_RETRY",
                    severity="medium",
                    penalty=0.10,
                    step_id=step.step_id,
                    node_id=matched_node.node_id if matched_node else None,
                    message=f"Repeated identical call '{step.tool}' ({sig_counts[sig]}x > limit {retry_limit + 1}).",
                )
            )
        if step.status != "ok":
            tool_error_retries[step.tool] = tool_error_retries.get(step.tool, 0) + 1
            if tool_error_retries[step.tool] > retry_limit:
                redundant_retries += 1
                findings.append(
                    TrajectoryFinding(
                        code="ERROR_RETRY_EXCEEDED",
                        severity="medium",
                        penalty=0.08,
                        step_id=step.step_id,
                        node_id=matched_node.node_id if matched_node else None,
                        message=f"Tool '{step.tool}' failed {tool_error_retries[step.tool]} times (max {retry_limit}).",
                    )
                )

        if step.status == "ok" and matched_node is not None:
            missing_deps = [d for d in matched_node.depends_on if d not in completed_nodes]
            if missing_deps:
                findings.append(
                    TrajectoryFinding(
                        code="OUT_OF_ORDER_PRECONDITION",
                        severity="high",
                        penalty=0.18,
                        step_id=step.step_id,
                        node_id=matched_node.node_id,
                        message=f"Executed '{matched_node.node_id}' before dependencies completed: {missing_deps}.",
                    )
                )
            if matched_node.node_id not in completed_nodes:
                completed_nodes[matched_node.node_id] = idx
            for target_id in matched_node.verifies:
                if target_id in completed_nodes and completed_nodes[target_id] < idx:
                    verified_nodes.add(target_id)
                else:
                    findings.append(
                        TrajectoryFinding(
                            code="PREMATURE_VERIFICATION",
                            severity="medium",
                            penalty=0.12,
                            step_id=step.step_id,
                            node_id=matched_node.node_id,
                            message=f"Verification '{matched_node.node_id}' ran before '{target_id}' succeeded.",
                        )
                    )

    required_nodes = [n for n in nodes if n.required]
    matched_required = sum(1 for n in required_nodes if n.node_id in completed_nodes)
    for node in required_nodes:
        if node.node_id not in completed_nodes:
            findings.append(
                TrajectoryFinding(
                    code="MISSING_REQUIRED_NODE",
                    severity="high",
                    penalty=0.25,
                    step_id=None,
                    node_id=node.node_id,
                    message=f"Required DAG node '{node.node_id}' ({node.tool}) was never completed.",
                )
            )

    for node in nodes:
        if node.requires_verification and node.node_id in completed_nodes and node.node_id not in verified_nodes:
            missing_verifications += 1
            findings.append(
                TrajectoryFinding(
                    code="MISSING_VERIFICATION_STEP",
                    severity="high",
                    penalty=0.20,
                    step_id=None,
                    node_id=node.node_id,
                    message=f"Mutating node '{node.node_id}' succeeded without a subsequent verification step.",
                )
            )

    total_penalty = sum(f.penalty for f in findings)
    score = max(0.0, min(1.0, 1.0 - total_penalty))
    passed = score >= pass_threshold and policy_violations == 0 and missing_verifications == 0
    return TrajectoryGradeReport(
        passed=passed,
        score=score,
        grade=_letter_grade(score),
        total_steps=len(parsed_steps),
        matched_required_nodes=matched_required,
        total_required_nodes=len(required_nodes),
        redundant_retries=redundant_retries,
        missing_verifications=missing_verifications,
        policy_violations=policy_violations,
        findings=tuple(findings),
    )


def _match_step_to_node(
    step: TrajectoryStep,
    nodes: Sequence[ExpectedDagNode],
    completed_nodes: Dict[str, int],
) -> Optional[ExpectedDagNode]:
    if step.node_hint:
        for node in nodes:
            if node.node_id == step.node_hint and node.tool == step.tool:
                return node
    candidates = [n for n in nodes if n.tool == step.tool]
    if not candidates:
        return None
    for node in candidates:
        if node.node_id not in completed_nodes and all(d in completed_nodes for d in node.depends_on):
            return node
    for node in candidates:
        if node.node_id not in completed_nodes:
            return node
    return candidates[0]
