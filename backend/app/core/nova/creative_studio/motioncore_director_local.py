"""Host-side director bridge. No model calls or public endpoint.
Only a trusted host may construct the asset catalog and grant execution.
"""
from dataclasses import dataclass
from .motioncore_local import produce_local
from .motioncore_pipeline import preflight

@dataclass(frozen=True)
class SceneRequest:
    asset_id: str
    dialogue: str
    start_frame: int
    end_frame: int
    fps: int = 24

def run_scene(request, *, catalog, manifest, scratch_root, approved=False):
    if approved is not True:
        raise PermissionError("Explicit execution approval required")
    if not isinstance(request, SceneRequest):
        raise TypeError("Expected structured scene request")
    if not isinstance(request.dialogue, str) or not request.dialogue.strip() or len(request.dialogue) > 5000:
        raise ValueError("Invalid dialogue")
    a,b,f = request.start_frame,request.end_frame,request.fps
    if any(type(v) is not int for v in (a,b,f)) or not (1 <= a < b <= 100000 and b-a < 1800 and 1 <= f <= 60):
        raise ValueError("Invalid segment")
    if request.asset_id not in catalog:
        raise ValueError("Unknown approved character asset")
    asset = catalog[request.asset_id]
    readiness = preflight()
    if not readiness["ready"]:
        return {"ok": False, "status": "blocked", "missing": readiness["missing"]}
    result = produce_local(scene=asset["scene"], model=asset["model"],
        config=asset["config"], manifest=manifest, rig=asset["rig"],
        face=asset["face"], action=asset["action"], viseme_map=asset["viseme_map"],
        text=request.dialogue, scratch_root=scratch_root, start_frame=a,
        end_frame=b, fps=f, approved=True)
    return {**result, "status": "awaiting_quality_review"}
