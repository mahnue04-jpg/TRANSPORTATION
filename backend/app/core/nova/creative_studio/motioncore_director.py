"""Local director orchestration; no LLM, network, deployment or billing calls."""
from dataclasses import dataclass
import math
from .motioncore_foundation import compile_timeline, authorize_external_cost


@dataclass(frozen=True)
class DirectorStep:
    operation: str
    arguments: dict


OPERATIONS = ("prepare_rig", "apply_motion", "align_audio", "apply_face",
              "render_segment", "mux_audio", "verify_output")


def validate_alignment(cues, duration_ms):
    """Validate externally generated phoneme/viseme intervals against real audio."""
    if not math.isfinite(duration_ms) or duration_ms <= 0:
        raise ValueError("Invalid audio duration")
    previous = 0
    result = []
    for start, end, label in cues:
        if not all(math.isfinite(v) for v in (start, end)):
            raise ValueError("Nonfinite alignment")
        if not previous <= start < end <= duration_ms or not isinstance(label, str) or not label.strip():
            raise ValueError("Invalid alignment interval")
        result.append((start, end, label))
        previous = end
    if not result:
        raise ValueError("Missing measured alignment")
    return tuple(result)


def execute_plan(steps, handlers, cues, duration_ms, *, approved=False):
    """Execute explicitly approved steps through trusted local handlers only.

    Handlers must be supplied by the host, isolated from project originals.
    This is an orchestration layer, not an AI model or a security sandbox.
    """
    authorize_external_cost(0, 0)
    compile_timeline(cues, duration_ms)
    steps = tuple(steps)
    if not approved:
        raise PermissionError("Explicit local execution approval required")
    if not steps or len(steps) > 64:
        raise ValueError("Invalid plan size")
    for step in steps:
        if step.operation not in OPERATIONS or not callable(handlers.get(step.operation)):
            raise RuntimeError("Unsupported or unavailable local operation")
        if not isinstance(step.arguments, dict):
            raise ValueError("Invalid operation arguments")
    if steps[-1].operation != "verify_output":
        raise ValueError("Plan must end with output verification")
    results = []
    for step in steps:
        result = handlers[step.operation](**step.arguments)
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise RuntimeError("Operation did not report success: " + step.operation)
        results.append({"operation": step.operation, "result": result})
    return results
