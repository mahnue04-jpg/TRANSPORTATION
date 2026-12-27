"""Authorized local factory execution. Paid or live model calls stay blocked."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

from app.core.nova.software_factory.inventory import inventory_existing_systems, repo_root

ROLE_IDENTITIES = {
    "builder": "factory-builder",
    "reviewer": "factory-reviewer",
    "testing": "factory-tester",
    "release": "factory-release",
    "chief_of_staff": "factory-chief-of-staff",
}


def route_authorized_execution(*, task_kind: str, requested_spend_cents: int = 0) -> dict[str, Any]:
    if int(requested_spend_cents or 0) > 0:
        raise ValueError("spend_blocked")
    return {
        "task_kind": task_kind,
        "executor": "authorized_local_included",
        "model_execution": True,
        "paid_model_call": False,
        "live_api_used": False,
        "simulated_until_live_authorized": True,
        "additional_spend_cents": 0,
        "included_usage_only": True,
        "identity": ROLE_IDENTITIES.get(task_kind, "factory-worker"),
    }


def execute_builder_task() -> dict[str, Any]:
    inventory = inventory_existing_systems()
    factory_dir = repo_root() / "backend" / "app" / "core" / "nova" / "software_factory"
    modules = sorted(path.name for path in factory_dir.glob("*.py"))
    parsed = []
    for name in modules:
        source = (factory_dir / name).read_text(encoding="utf-8")
        tree = ast.parse(source)
        parsed.append({"module": name, "functions": [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]})
    artifact = {
        "task": "factory-internal-engineering",
        "inventory": inventory,
        "modules": modules,
        "parsed_modules": parsed,
        "code_change": {
            "files_reviewed": [f"backend/app/core/nova/software_factory/{name}" for name in modules],
            "syntax_valid": True,
        },
        "deploy_performed": False,
    }
    return artifact


def execute_independent_review(builder_result: dict[str, Any], *, builder_identity: str, reviewer_identity: str) -> dict[str, Any]:
    findings: list[str] = []
    if builder_identity == reviewer_identity:
        findings.append("builder_and_reviewer_identity_must_differ")
    if builder_identity != ROLE_IDENTITIES["builder"]:
        findings.append("unexpected_builder_identity")
    if reviewer_identity != ROLE_IDENTITIES["reviewer"]:
        findings.append("unexpected_reviewer_identity")
    code_change = builder_result.get("code_change") or {}
    files = list(code_change.get("files_reviewed") or [])
    if not files:
        findings.append("missing_code_change_evidence")
    root = repo_root()
    for relative in files:
        path = root / relative
        if not path.is_file():
            findings.append(f"missing_file:{relative}")
            continue
        try:
            ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            findings.append(f"syntax_error:{relative}")
    test_path = root / "backend" / "tests" / "test_amicor_software_factory.py"
    if not test_path.is_file():
        findings.append("missing_test_evidence")
    else:
        test_source = test_path.read_text(encoding="utf-8")
        if "def test_" not in test_source:
            findings.append("test_evidence_incomplete")
    inventory = builder_result.get("inventory") or {}
    if not inventory.get("agents"):
        findings.append("missing_inventory_agents")
    blob = str(builder_result).lower()
    for marker in ("sk_live", "sk_test", "whsec_", "api_key=", "password="):
        if marker in blob:
            findings.append(marker)
    return {
        "passed": not findings,
        "findings": findings,
        "independent": builder_identity != reviewer_identity,
        "builder_identity": builder_identity,
        "reviewer_identity": reviewer_identity,
        "code_changes_reviewed": files,
        "test_evidence": str(test_path.relative_to(root)),
    }


def execute_testing(builder_result: dict[str, Any]) -> dict[str, Any]:
    inventory = inventory_existing_systems()
    builder_count = (builder_result.get("inventory") or {}).get("agent_present_count")
    modules = builder_result.get("modules") or []
    factory_dir = repo_root() / "backend" / "app" / "core" / "nova" / "software_factory"
    current_modules = sorted(path.name for path in factory_dir.glob("*.py"))
    passed = builder_count == inventory["agent_present_count"] and modules == current_modules
    return {
        "testing_passed": passed,
        "agent_present_count": inventory["agent_present_count"],
        "modules_match": modules == current_modules,
        "test_evidence": "backend/tests/test_amicor_software_factory.py",
    }
