"""experiments.py — Runtime configuration and detection of active experiments."""

from __future__ import annotations

import ast
import os
import re
from typing import Any, Dict, Optional, Sequence, Set, Tuple

_KNOWN_EXPERIMENTS: Set[str] = {
    "structured_blame",
    "anti_pruning_gate",
    "tier2_meta_auditor",
    "skip_spec_qa",
    "no_slugs_in_tests",
    "edge_cases",
}

_OVERRIDE_EXPERIMENTS: Set[str] | None = None


def _normalize_experiment(name: str) -> str:
    return name.strip().lower().replace("-", "_")


def get_active_experiments() -> Set[str]:
    """Resolves all currently active experiment identifiers.

    Reads from:
    1. _OVERRIDE_EXPERIMENTS (if explicitly set for testing/harness)
    2. AUTOFAB_EXPERIMENT (comma-separated list of experiment names)
    """
    if _OVERRIDE_EXPERIMENTS is not None:
        return set(_OVERRIDE_EXPERIMENTS)

    active: Set[str] = set()

    # 1. Comma-separated list in AUTOFAB_EXPERIMENT
    raw_env = os.environ.get("AUTOFAB_EXPERIMENT", "").strip()
    if raw_env and raw_env.lower() not in ("0", "false", "no", "none", "off"):
        for item in raw_env.split(","):
            token = _normalize_experiment(item)
            if token:
                active.add(token)

    # 2. Role descriptor discovery (.autofab_role.json in cwd or parents)
    if not active:
        try:
            curr = os.getcwd()
            while curr and curr != os.path.dirname(curr):
                cfg_candidates = (".autofab_role.json", ".cleanroom_role.json")
                for c_name in cfg_candidates:
                    cp = os.path.join(curr, c_name)
                    if os.path.isfile(cp):
                        try:
                            import json

                            with open(cp, "r", encoding="utf-8") as f:
                                r_data = json.load(f)
                            for exp in r_data.get("experiments", []):
                                token = _normalize_experiment(str(exp))
                                if token:
                                    active.add(token)
                        except Exception:
                            pass
                        break
                if active:
                    break

                toml_candidates = ("autofab.toml", "cleanroom.toml")
                for t_name in toml_candidates:
                    tp = os.path.join(curr, t_name)
                    if os.path.isfile(tp):
                        try:
                            import tomllib

                            with open(tp, "rb") as f:
                                t_data = tomllib.load(f)
                            for exp in t_data.get("experiments", []):
                                token = _normalize_experiment(str(exp))
                                if token:
                                    active.add(token)
                        except Exception:
                            pass
                        break
                if active:
                    break

                ep = os.path.join(curr, ".env")
                if os.path.isfile(ep):
                    try:
                        with open(ep, "r", encoding="utf-8") as f:
                            for line in f:
                                line = line.strip()
                                if line.startswith("AUTOFAB_EXPERIMENT="):
                                    val = line.split("=", 1)[1].strip().strip("\"'")
                                    for item in val.split(","):
                                        token = _normalize_experiment(item)
                                        if token:
                                            active.add(token)
                    except Exception:
                        pass
                if active:
                    break

                curr = os.path.dirname(curr)
        except Exception:
            pass

    return active


def is_experiment_active(experiment_name: str) -> bool:
    """Returns True if the designated experiment identifier is currently active."""
    norm = _normalize_experiment(experiment_name)
    return norm in get_active_experiments()


def set_active_experiments(experiments: Sequence[str] | Set[str] | str | None) -> None:
    """Explicitly overrides active experiments (primarily for testing and direct harness configuration)."""
    global _OVERRIDE_EXPERIMENTS
    if experiments is None:
        _OVERRIDE_EXPERIMENTS = None
    elif isinstance(experiments, str):
        if experiments.strip().lower() in ("0", "false", "no", "none", "off", ""):
            _OVERRIDE_EXPERIMENTS = set()
        else:
            _OVERRIDE_EXPERIMENTS = {
                _normalize_experiment(e) for e in experiments.split(",") if e.strip()
            }
    else:
        _OVERRIDE_EXPERIMENTS = {
            _normalize_experiment(e) for e in experiments if e.strip()
        }


def eval_condition(expr: str, active_experiments: Optional[Set[str]] = None) -> bool:
    """Evaluates a conditional expression string against the active experiment set.

    Supports:
    - experiment:<name>, experiment.<name>, or <name>
    - not <expr>
    - <expr1> and <expr2>
    - <expr1> or <expr2>
    - (<expr>)
    """
    if active_experiments is None:
        active_experiments = get_active_experiments()
    norm_expr = expr.strip()
    norm_expr = re.sub(r"\bexperiment:([a-zA-Z0-9_-]+)\b", r"\1", norm_expr)
    norm_expr = re.sub(
        r"\b([a-zA-Z_][a-zA-Z0-9_-]*)\b",
        lambda m: m.group(1)
        if m.group(1).lower() in ("and", "or", "not", "true", "false")
        else m.group(1).replace("-", "_"),
        norm_expr,
    )

    try:
        parsed = ast.parse(norm_expr, mode="eval")
    except SyntaxError as e:
        raise ValueError(f"Invalid conditional expression syntax: '{expr}'") from e

    def _eval(node: ast.AST) -> bool:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        elif isinstance(node, ast.Name):
            nid = node.id.lower()
            if nid in ("true", "1"):
                return True
            if nid in ("false", "0"):
                return False
            return nid.replace("-", "_") in active_experiments
        elif isinstance(node, ast.Attribute):
            return node.attr.lower().replace("-", "_") in active_experiments
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not _eval(node.operand)
        elif isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                return all(_eval(v) for v in node.values)
            elif isinstance(node.op, ast.Or):
                return any(_eval(v) for v in node.values)
        raise ValueError(
            f"Unsupported AST node in condition '{expr}': {type(node).__name__}"
        )

    return _eval(parsed)


def get_experiments_for_scope(
    root: str, dir_scope: Optional[str] = None
) -> Set[str]:
    """Resolves active experiments, falling back to dir_scope's autofab.toml when unset."""
    active = get_active_experiments()
    if active or _OVERRIDE_EXPERIMENTS is not None or not dir_scope:
        return active
    if os.environ.get("AUTOFAB_EXPERIMENT", "").strip():
        return active

    import tomllib

    abs_root = os.path.abspath(root)
    curr = os.path.abspath(
        dir_scope if os.path.isabs(dir_scope) else os.path.join(abs_root, dir_scope)
    )
    while curr:
        for t_name in ("autofab.toml", "cleanroom.toml"):
            tp = os.path.join(curr, t_name)
            if os.path.isfile(tp):
                try:
                    with open(tp, "rb") as f:
                        t_data = tomllib.load(f)
                    exps = t_data.get("experiments")
                    if isinstance(exps, list) and exps:
                        return {
                            _normalize_experiment(str(e))
                            for e in exps
                            if str(e).strip()
                        }
                except (OSError, tomllib.TOMLDecodeError):
                    pass
        if curr == abs_root or curr == os.path.dirname(curr):
            break
        curr = os.path.dirname(curr)
    return active


_DEP_FIELDS = (
    "role_deps",
    "star_role_deps",
    "feedback_role_deps",
    "star_feedback_role_deps",
    "silent_role_deps",
    "stub_role_deps",
    "silent_cross_role_deps",
)


def apply_experiment_conditions_to_raw_roles(
    raw_roles: Dict[str, Dict[str, Any]],
    active_experiments: Set[str],
    component_override_keys: Sequence[str] = (
        "interface",
        "implementation",
        "external",
        "assembly",
    ),
) -> Tuple[Dict[str, Dict[str, Any]], Set[str]]:
    """Evaluates `enabled_if` and `when` blocks against active experiments and prunes disabled roles."""
    filtered: Dict[str, Dict[str, Any]] = {}
    skipped: Set[str] = set()

    for rname, rkwargs in raw_roles.items():
        if not isinstance(rkwargs, dict):
            continue
        enabled_if = rkwargs.get("enabled_if")
        if isinstance(enabled_if, str) and enabled_if.strip():
            if not eval_condition(enabled_if, active_experiments):
                skipped.add(rname.split(":")[-1])
                continue

        eff = dict(rkwargs)
        when_blocks = eff.get("when")
        is_enabled = True
        if isinstance(when_blocks, list):
            for block in when_blocks:
                if not isinstance(block, dict):
                    continue
                cond = block.get("condition")
                if not isinstance(cond, str) or not cond.strip():
                    continue
                if eval_condition(cond, active_experiments):
                    if block.get("enabled") is False:
                        is_enabled = False
                        break
                    for k, v in block.items():
                        if k not in ("condition", "enabled"):
                            eff[k] = v
        if not is_enabled:
            skipped.add(rname.split(":")[-1])
            continue
        filtered[rname] = eff

    if skipped:
        for eff in filtered.values():
            for dep_field in _DEP_FIELDS:
                if dep_field in eff and isinstance(eff[dep_field], (list, tuple)):
                    eff[dep_field] = [
                        d for d in eff[dep_field] if str(d).split(":")[-1] not in skipped
                    ]
            for ctype in component_override_keys:
                c_cfg = eff.get(ctype)
                if isinstance(c_cfg, dict) and isinstance(
                    c_cfg.get("silent_cross_role_deps"), (list, tuple)
                ):
                    c_eff = dict(c_cfg)
                    c_eff["silent_cross_role_deps"] = [
                        d
                        for d in c_eff["silent_cross_role_deps"]
                        if str(d).split(":")[-1] not in skipped
                    ]
                    eff[ctype] = c_eff

    return filtered, skipped


def clear_active_experiments() -> None:
    """Resets active experiment overrides."""
    global _OVERRIDE_EXPERIMENTS
    _OVERRIDE_EXPERIMENTS = None
