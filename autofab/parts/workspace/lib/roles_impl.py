"""Low-level implementation for roles_impl."""

from __future__ import annotations

import ast
import json
import os
import tomllib
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from support.lib.lifecycle import auto_initialize, get_singleton, singleton
from autofab.parts.agent.lib import session as agent_session

try:
    from support.lib import app_info, experiments
except Exception:
    import app_info  # type: ignore
    import experiments  # type: ignore
from . import role_registry, roles

# Contract: Caches parsed role definitions keyed by file path and modified timestamp.
_ROLE_CACHE: Dict[str, Tuple[float, Dict[str, roles.RoleDefinition]]] = {}

_COMPONENT_OVERRIDE_KEYS = ("interface", "implementation", "external", "assembly")


def _resolve_guide_path(guide_label: str) -> str:
    """Normalizes a guide label or path from role configuration."""
    if guide_label.startswith("//"):
        guide_clean = guide_label.lstrip("/")
        if ":" in guide_clean:
            pkg, tgt = guide_clean.split(":", 1)
            return f"{pkg}/{tgt}.md"
        return f"{guide_clean}.md"
    if guide_label.endswith(".md"):
        return guide_label
    if guide_label:
        return f"{guide_label.lstrip(':')}.md"
    return ""


def _discover_root(repo_root: Optional[str] = None) -> str:
    """Discovers repository root directory from argument, registry, or ambient environment."""
    if repo_root and os.path.isdir(repo_root):
        return os.path.abspath(repo_root)
    try:
        reg = get_singleton(role_registry.WorkspaceRegistry)
        return reg.discover_repository_root(repo_root)
    except Exception:
        pass
    bwd = os.environ.get("BUILD_WORKSPACE_DIRECTORY", "")
    if bwd and os.path.isdir(bwd):
        return os.path.abspath(bwd)
    return os.path.abspath(os.getcwd())


def _parse_pat_to_glob(pat: str) -> Tuple[str, str, str]:
    """Decomposes a source path pattern into its directory, stem suffix, and extension."""
    if not pat:
        return "", "", ""
    parts = pat.split("/")
    d = parts[1] if len(parts) > 1 else ""
    f = parts[-1]
    stem, ext = os.path.splitext(f)
    suffix = ""
    if "_" in stem and not stem.startswith("{"):
        suffix = stem.replace("{unit_name}", "")
    return d, suffix, ext


class _SafeFormatDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _format_with_params(val: Any, params: Dict[str, str]) -> Any:
    if not params:
        return val
    if isinstance(val, str):
        return val.format_map(_SafeFormatDict(params))
    if isinstance(val, list):
        return [_format_with_params(v, params) for v in val]
    if isinstance(val, tuple):
        return tuple(_format_with_params(v, params) for v in val)
    if isinstance(val, dict):
        return {k: _format_with_params(v, params) for k, v in val.items()}
    return val


_INTERPOLATED_ROLE_FIELDS = (
    "src_pattern",
    "src_patterns",
    "readonly_file_patterns",
    "verify_template",
    "role_deps",
    "star_role_deps",
    "feedback_role_deps",
    "star_feedback_role_deps",
    "silent_role_deps",
    "stub_role_deps",
    "silent_cross_role_deps",
    "common_spec_roles",
    "audit_tag",
    "template",
    "template_command",
    "when",
)


def _expand_role_instances(
    raw_roles: Dict[str, Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    import copy

    expanded: Dict[str, Dict[str, Any]] = {}
    for rname, rkwargs in raw_roles.items():
        if not isinstance(rkwargs, dict):
            continue
        base = copy.deepcopy(rkwargs)
        instances = base.pop("instances", None)
        base_params = {str(k): str(v) for k, v in (base.get("params") or {}).items()}
        if not base.get("abstract", False):
            formatted_base = copy.deepcopy(base)
            for fld in _INTERPOLATED_ROLE_FIELDS:
                if fld in formatted_base:
                    formatted_base[fld] = _format_with_params(
                        formatted_base[fld], base_params
                    )
            expanded[rname] = formatted_base
        else:
            abstract_base = copy.deepcopy(base)
            abstract_base["pipeline"] = "__abstract__"
            expanded[rname] = abstract_base
        if isinstance(instances, dict):
            for inst_id, inst_cfg in instances.items():
                if not isinstance(inst_cfg, dict):
                    continue
                merged = copy.deepcopy(base)
                merged.pop("abstract", None)
                inst_params = dict(base_params)
                if isinstance(inst_cfg.get("params"), dict):
                    for pk, pv in inst_cfg["params"].items():
                        inst_params[str(pk)] = str(pv)
                for k, v in inst_cfg.items():
                    if k != "params":
                        merged[k] = copy.deepcopy(v)
                merged["params"] = inst_params
                for fld in _INTERPOLATED_ROLE_FIELDS:
                    if fld in merged:
                        merged[fld] = _format_with_params(merged[fld], inst_params)
                inst_name = str(inst_cfg.get("name") or f"{rname}_{inst_id}")
                expanded[inst_name] = merged
    return expanded


def _build_role_definitions(
    raw_roles: Dict[str, Dict[str, Any]],
    raw_fused: Optional[Dict[str, Dict[str, Any]]] = None,
    active_experiments: Optional[Set[str]] = None,
) -> Dict[str, roles.RoleDefinition]:
    """Builds role definition records from raw role declaration attributes."""
    # Contract: __orphan__ - MUST return validated role definitions parsed from raw role attribute dictionaries.
    exp_set = (
        active_experiments
        if active_experiments is not None
        else experiments.get_active_experiments()
    )
    raw_roles = _expand_role_instances(raw_roles)
    raw_roles, skipped_roles = experiments.apply_experiment_conditions_to_raw_roles(
        raw_roles, exp_set, component_override_keys=_COMPONENT_OVERRIDE_KEYS
    )
    # Contract: Identifies auditor roles based on missing src_pattern or explicit audit_tag.
    auditor_roles = {
        r.split(":")[-1]
        for r, kwargs in raw_roles.items()
        if not (kwargs.get("src_pattern") or kwargs.get("src_patterns"))
        or kwargs.get("audit_tag")
    }

    role_defs: Dict[str, roles.RoleDefinition] = {}
    fused_candidates: Dict[str, Dict[str, Any]] = dict(raw_fused or {})
    explicit_ro_roles: set[str] = set()

    for rname, rkwargs in raw_roles.items():
        if rkwargs.get("fused_roles"):
            fused_candidates[rname] = rkwargs
            continue
        raw_role_deps = rkwargs.get("role_deps") or []
        raw_star_deps = rkwargs.get("star_role_deps") or []
        raw_fb_deps = rkwargs.get("feedback_role_deps") or []
        raw_star_fb_deps = rkwargs.get("star_feedback_role_deps") or []
        raw_silent_deps = rkwargs.get("silent_role_deps") or []

        role_deps_clean = {d.split(":")[-1] for d in raw_role_deps}
        star_deps_clean = {d.split(":")[-1] for d in raw_star_deps}
        fb_deps_clean = {d.split(":")[-1] for d in raw_fb_deps}
        star_fb_deps_clean = {d.split(":")[-1] for d in raw_star_fb_deps}
        silent_deps_clean = {d.split(":")[-1] for d in raw_silent_deps}

        # Contract: Postcondition - WHEN feedback role dependencies are redundantly declared as role dependencies, MUST raise ValueError.
        redundant_fb = role_deps_clean & fb_deps_clean
        if redundant_fb:
            raise ValueError(
                f"Role '{rname}' redundantly declares feedback_role_deps {sorted(redundant_fb)} in role_deps. "
                "feedback_role_deps are implicitly role_deps."
            )

        # Contract: Postcondition - WHEN star role dependencies are redundantly declared as role dependencies, MUST raise ValueError.
        redundant_star = role_deps_clean & star_deps_clean
        if redundant_star:
            raise ValueError(
                f"Role '{rname}' redundantly declares star_role_deps {sorted(redundant_star)} in role_deps. "
                "star_role_deps are implicitly role_deps."
            )

        # Contract: Postcondition - WHEN star feedback role dependencies are redundantly declared in feedback_role_deps, star_role_deps, or role_deps, MUST raise ValueError.
        redundant_star_fb = fb_deps_clean & star_fb_deps_clean
        if redundant_star_fb:
            raise ValueError(
                f"Role '{rname}' redundantly declares star_feedback_role_deps {sorted(redundant_star_fb)} in feedback_role_deps. "
                "star_feedback_role_deps are implicitly feedback_role_deps."
            )

        redundant_star_fb_star = star_deps_clean & star_fb_deps_clean
        if redundant_star_fb_star:
            raise ValueError(
                f"Role '{rname}' redundantly declares star_feedback_role_deps {sorted(redundant_star_fb_star)} in star_role_deps. "
                "star_feedback_role_deps are implicitly star_role_deps."
            )

        redundant_star_fb_role = role_deps_clean & star_fb_deps_clean
        if redundant_star_fb_role:
            raise ValueError(
                f"Role '{rname}' redundantly declares star_feedback_role_deps {sorted(redundant_star_fb_role)} in role_deps. "
                "star_feedback_role_deps are implicitly role_deps."
            )

        # Contract: Postcondition - WHEN a dependency is declared as both a role dependency and a silent role dependency, MUST raise ValueError.
        conflicting_silent = silent_deps_clean & (
            role_deps_clean | star_deps_clean | fb_deps_clean | star_fb_deps_clean
        )
        if conflicting_silent:
            raise ValueError(
                f"Role '{rname}' declares dependency {sorted(conflicting_silent)} as both a role dependency and a silent role dependency."
            )

        # Contract: Postcondition - WHEN an auditor role is declared as a role dependency, a star role dependency, or a feedback role dependency, MUST raise ValueError.
        auditor_in_role = role_deps_clean & auditor_roles
        if auditor_in_role:
            raise ValueError(
                f"Role '{rname}' declares auditor role {sorted(auditor_in_role)} in role_deps. "
                "Auditor roles can only be silent_role_deps."
            )

        auditor_in_star = star_deps_clean & auditor_roles
        if auditor_in_star:
            raise ValueError(
                f"Role '{rname}' declares auditor role {sorted(auditor_in_star)} in star_role_deps. "
                "Auditor roles can only be silent_role_deps."
            )

        auditor_in_fb = fb_deps_clean & auditor_roles
        if auditor_in_fb:
            raise ValueError(
                f"Role '{rname}' declares auditor role {sorted(auditor_in_fb)} in feedback_role_deps. "
                "Auditor roles can only be silent_role_deps."
            )

        auditor_in_star_fb = star_fb_deps_clean & auditor_roles
        if auditor_in_star_fb:
            raise ValueError(
                f"Role '{rname}' declares auditor role {sorted(auditor_in_star_fb)} in star_feedback_role_deps. "
                "Auditor roles can only be silent_role_deps."
            )

        # Contract: Derives writable and readonly file patterns from source pattern(s) and dependencies.
        raw_pats = rkwargs.get("src_patterns")
        if isinstance(raw_pats, (list, tuple)):
            pats = [str(p) for p in raw_pats if p]
        elif rkwargs.get("src_pattern"):
            pats = [str(rkwargs["src_pattern"])]
        else:
            pats = []
        pat = pats[0] if pats else ""
        writable: List[str] = []
        for p in pats:
            d, sfx, ext = _parse_pat_to_glob(p)
            if d and ext:
                w_glob = f"{d}/*{sfx}{ext}"
                if w_glob not in writable:
                    writable.append(w_glob)
        raw_explicit_ro = rkwargs.get("readonly_file_patterns")
        readonly: List[str] = (
            [str(p) for p in raw_explicit_ro if p]
            if isinstance(raw_explicit_ro, (list, tuple)) and raw_explicit_ro
            else []
        )
        if readonly:
            explicit_ro_roles.add(rname)
        deps = (
            list(raw_role_deps)
            + list(raw_star_deps)
            + list(raw_fb_deps)
            + list(raw_star_fb_deps)
            + list(rkwargs.get("common_spec_roles") or [])
        )
        for dep in deps:
            dname = dep.split(":")[-1]
            dep_kwargs = raw_roles.get(dname, {})
            dep_raw_pats = dep_kwargs.get("src_patterns")
            if isinstance(dep_raw_pats, (list, tuple)):
                dep_pats = [str(p) for p in dep_raw_pats if p]
            elif dep_kwargs.get("src_pattern"):
                dep_pats = [str(dep_kwargs["src_pattern"])]
            else:
                dep_pats = []
            for dpat in dep_pats:
                dd, dsfx, dext = _parse_pat_to_glob(dpat)
                if dd and dext:
                    p = f"{dd}/*{dsfx}{dext}"
                    if p not in readonly and p not in writable:
                        readonly.append(p)
        # Contract: Resolves guide path from configured guide label.
        guide_path = _resolve_guide_path(str(rkwargs.get("guide") or ""))

        component_overrides: Dict[str, roles.ComponentRoleOverrides] = {}
        for ctype in _COMPONENT_OVERRIDE_KEYS:
            c_cfg = rkwargs.get(ctype)
            if isinstance(c_cfg, dict):
                c_guide = _resolve_guide_path(str(c_cfg.get("guide") or ""))
                component_overrides[ctype] = roles.ComponentRoleOverrides(
                    guide_path=c_guide,
                    verify_template=c_cfg.get("verify_template") or "",
                    verification_success_message=c_cfg.get(
                        "verification_success_message"
                    )
                    or "",
                    task_prompt=c_cfg.get("prompt_template") or None,
                    template_command=c_cfg.get("template_command") or "",
                    silent_cross_role_deps=tuple(
                        c_cfg.get("silent_cross_role_deps") or ()
                    ),
                )

        if (
            rkwargs.get("guide")
            or any(ov.guide_path for ov in component_overrides.values())
        ) and "guides/*.md" not in readonly:
            readonly.append("guides/*.md")

        audit_tag = (
            str(rkwargs["audit_tag"]).strip()
            if rkwargs.get("audit_tag")
            else (f"{rname.upper()}_AUDIT" if not pat else None)
        )

        role_defs[rname] = roles.RoleDefinition(
            role_name=rname,
            guide_path=guide_path,
            writable_file_patterns=writable,
            readonly_file_patterns=readonly,
            feedback_role_deps=[
                d.split(":")[-1] for d in (rkwargs.get("feedback_role_deps") or [])
            ],
            src_pattern=pat,
            src_patterns=tuple(pats),
            role_deps=rkwargs.get("role_deps") or [],
            star_role_deps=rkwargs.get("star_role_deps") or [],
            silent_role_deps=rkwargs.get("silent_role_deps") or [],
            stub_role_deps=rkwargs.get("stub_role_deps") or [],
            silent_cross_role_deps=rkwargs.get("silent_cross_role_deps") or [],
            active_component_types=rkwargs.get("active_component_types") or [],
            verify_template=rkwargs.get("verify_template") or "",
            verification_success_message=rkwargs.get("verification_success_message")
            or "",
            persona=rkwargs.get("persona") or "",
            workspace_files=rkwargs.get("workspace_files") or [],
            tools=rkwargs.get("tools") or [],
            derive_build_template=rkwargs.get("derive_build_template") or "",
            audit_tag=audit_tag,
            task_prompt=rkwargs.get("prompt_template") or None,
            template=rkwargs.get("template") or "",
            template_command=rkwargs.get("template_command") or "",
            pipeline=str(rkwargs["pipeline"]).strip().lower()
            if rkwargs.get("pipeline")
            else None,
            fused_roles=(),
            common_spec_roles=rkwargs.get("common_spec_roles") or (),
            star_feedback_role_deps=[
                d.split(":")[-1] for d in (rkwargs.get("star_feedback_role_deps") or [])
            ],
            component_overrides=component_overrides,
            auto_submit=bool(rkwargs.get("auto_submit", True)),
            split_component_workspaces=bool(
                rkwargs.get("split_component_workspaces", False)
            ),
            params={str(k): str(v) for k, v in (rkwargs.get("params") or {}).items()},
            dag_node=bool(rkwargs.get("dag_node", False)),
        )

    # Expand parameterized fused role instances and apply experiment conditions
    expanded_fused: Dict[str, Dict[str, Any]] = {}
    import copy

    for fname, fkwargs in fused_candidates.items():
        if not isinstance(fkwargs, dict):
            continue
        f_base = copy.deepcopy(fkwargs)
        f_instances = f_base.pop("instances", None)
        if not f_base.get("abstract", False):
            expanded_fused[fname] = f_base
        if isinstance(f_instances, dict):
            base_params = {
                str(k): str(v) for k, v in (f_base.get("params") or {}).items()
            }
            for inst_id, inst_cfg in f_instances.items():
                if not isinstance(inst_cfg, dict):
                    continue
                merged = copy.deepcopy(f_base)
                merged.pop("abstract", None)
                inst_params = dict(base_params)
                if isinstance(inst_cfg.get("params"), dict):
                    for pk, pv in inst_cfg["params"].items():
                        inst_params[str(pk)] = str(pv)
                for k, v in inst_cfg.items():
                    if k != "params":
                        merged[k] = copy.deepcopy(v)
                merged["params"] = inst_params
                merged.setdefault("dag_node", True)
                inst_name = str(inst_cfg.get("name") or f"{fname}_{inst_id}")
                expanded_fused[inst_name] = merged

    expanded_fused, _skipped_fused = experiments.apply_experiment_conditions_to_raw_roles(
        expanded_fused, exp_set, component_override_keys=_COMPONENT_OVERRIDE_KEYS
    )

    # Process fused role definitions
    for fname, fkwargs in expanded_fused.items():
        f_params = {str(k): str(v) for k, v in (fkwargs.get("params") or {}).items()}
        constituents = fkwargs.get("roles") or fkwargs.get("fused_roles") or []
        constituents_clean_raw = tuple(
            c.split(":")[-1].strip().lower()
            for c in constituents
            if c.split(":")[-1].strip().lower() not in skipped_roles
        )
        is_dag_node = bool(fkwargs.get("dag_node", False))

        # Plumb fused-role parameters down to constituent roles when params are present
        if f_params and is_dag_node:
            plumbed_names: List[str] = []
            constituents_set = set(constituents_clean_raw)
            for c in constituents_clean_raw:
                base_c = role_defs.get(c)
                if not base_c:
                    continue
                c_inst_name = f"{fname}__{c}"
                plumbed_names.append(c_inst_name)
                c_pats = tuple(
                    _format_with_params(p, f_params)
                    for p in (base_c.src_patterns or ([base_c.src_pattern] if base_c.src_pattern else []))
                )
                c_pat = c_pats[0] if c_pats else ""
                c_writable: List[str] = []
                for p in c_pats:
                    d, sfx, ext = _parse_pat_to_glob(p)
                    if d and ext:
                        wg = f"{d}/*{sfx}{ext}"
                        if wg not in c_writable:
                            c_writable.append(wg)

                def _remap_dep(d_str: str) -> str:
                    formatted = _format_with_params(d_str, f_params)
                    clean_d = formatted.split(":")[-1]
                    if clean_d in constituents_set:
                        return f"{fname}__{clean_d}"
                    return formatted

                c_role_deps = tuple(_remap_dep(d) for d in base_c.role_deps)
                c_star_deps = tuple(_remap_dep(d) for d in base_c.star_role_deps)
                c_fb_deps = tuple(_remap_dep(d) for d in base_c.feedback_role_deps)
                c_star_fb_deps = tuple(_remap_dep(d) for d in base_c.star_feedback_role_deps)
                c_readonly: List[str] = [
                    rp for rp in base_c.readonly_file_patterns if rp not in base_c.writable_file_patterns
                ]
                for dep in list(c_role_deps) + list(c_star_deps) + list(c_fb_deps) + list(c_star_fb_deps):
                    dep_clean = dep.split(":")[-1]
                    dep_def = role_defs.get(dep_clean)
                    if dep_def:
                        for dp in (dep_def.src_patterns or ([dep_def.src_pattern] if dep_def.src_pattern else [])):
                            dd, dsfx, dext = _parse_pat_to_glob(dp)
                            if dd and dext:
                                rg = f"{dd}/*{dsfx}{dext}"
                                if rg not in c_readonly and rg not in c_writable:
                                    c_readonly.append(rg)

                c_comp_ovs = {
                    ct: roles.ComponentRoleOverrides(
                        guide_path=ov.guide_path,
                        verify_template=_format_with_params(ov.verify_template, f_params),
                        verification_success_message=ov.verification_success_message,
                        task_prompt=ov.task_prompt,
                        template_command=_format_with_params(ov.template_command, f_params),
                        silent_cross_role_deps=tuple(
                            _remap_dep(d) for d in ov.silent_cross_role_deps
                        ),
                    )
                    for ct, ov in base_c.component_overrides.items()
                }
                role_defs[c_inst_name] = roles.RoleDefinition(
                    role_name=c_inst_name,
                    guide_path=base_c.guide_path,
                    writable_file_patterns=c_writable,
                    readonly_file_patterns=c_readonly,
                    feedback_role_deps=c_fb_deps,
                    src_pattern=c_pat,
                    src_patterns=c_pats,
                    role_deps=c_role_deps,
                    star_role_deps=c_star_deps,
                    silent_role_deps=tuple(_remap_dep(d) for d in base_c.silent_role_deps),
                    stub_role_deps=tuple(_remap_dep(d) for d in base_c.stub_role_deps),
                    silent_cross_role_deps=tuple(_remap_dep(d) for d in base_c.silent_cross_role_deps),
                    active_component_types=base_c.active_component_types,
                    verify_template=_format_with_params(base_c.verify_template, f_params),
                    verification_success_message=base_c.verification_success_message,
                    persona=base_c.persona,
                    workspace_files=base_c.workspace_files,
                    tools=base_c.tools,
                    derive_build_template=base_c.derive_build_template,
                    audit_tag=_format_with_params(base_c.audit_tag, f_params) if base_c.audit_tag else None,
                    task_prompt=base_c.task_prompt,
                    template=_format_with_params(base_c.template, f_params),
                    template_command=_format_with_params(base_c.template_command, f_params),
                    pipeline="__constituent__",
                    fused_roles=(),
                    common_spec_roles=tuple(_remap_dep(d) for d in base_c.common_spec_roles),
                    star_feedback_role_deps=c_star_fb_deps,
                    component_overrides=c_comp_ovs,
                    auto_submit=base_c.auto_submit,
                    split_component_workspaces=base_c.split_component_workspaces,
                    params=f_params,
                    dag_node=False,
                )
            constituents_clean = tuple(plumbed_names)
        else:
            constituents_clean = constituents_clean_raw

        writable_set: List[str] = []
        readonly_set: List[str] = ["guides/*.md"]
        tools_set: List[str] = []
        inherited_pipeline = (
            str(fkwargs["pipeline"]).strip().lower()
            if fkwargs.get("pipeline")
            else None
        )

        for c in constituents_clean:
            c_def = role_defs.get(c)
            if c_def:
                for wp in c_def.writable_file_patterns:
                    if wp not in writable_set:
                        writable_set.append(wp)
                for rp in c_def.readonly_file_patterns:
                    if rp not in readonly_set:
                        readonly_set.append(rp)
                for t in c_def.tools:
                    if t not in tools_set:
                        tools_set.append(t)
                if not inherited_pipeline and c_def.pipeline and c_def.pipeline != "__constituent__":
                    inherited_pipeline = c_def.pipeline

        # Remove writable patterns from readonly set
        readonly_filtered = [p for p in readonly_set if p not in writable_set]

        guide_label = str(fkwargs.get("guide") or "")
        if guide_label:
            fused_guide = _resolve_guide_path(guide_label)
        else:
            first_c = constituents_clean[0] if constituents_clean else ""
            fused_guide = role_defs[first_c].guide_path if first_c in role_defs else ""

        f_role_deps = tuple(
            _format_with_params(d, f_params).split(":")[-1]
            for d in (fkwargs.get("role_deps") or ())
        )
        f_star_deps = tuple(
            _format_with_params(d, f_params).split(":")[-1]
            for d in (fkwargs.get("star_role_deps") or ())
        )
        f_fb_deps = tuple(
            _format_with_params(d, f_params).split(":")[-1]
            for d in (fkwargs.get("feedback_role_deps") or ())
        )
        f_star_fb_deps = tuple(
            _format_with_params(d, f_params).split(":")[-1]
            for d in (fkwargs.get("star_feedback_role_deps") or ())
        )
        f_common_specs = tuple(
            _format_with_params(d, f_params)
            for d in (fkwargs.get("common_spec_roles") or ())
        )

        role_defs[fname] = roles.RoleDefinition(
            role_name=fname,
            guide_path=fused_guide,
            writable_file_patterns=writable_set,
            readonly_file_patterns=readonly_filtered,
            feedback_role_deps=f_fb_deps,
            src_pattern="",
            src_patterns=(),
            role_deps=f_role_deps,
            star_role_deps=f_star_deps,
            silent_role_deps=(),
            stub_role_deps=(),
            silent_cross_role_deps=(),
            active_component_types=(),
            verify_template="",
            verification_success_message="",
            persona=fkwargs.get("persona") or f"{fname.capitalize()} Engineer",
            workspace_files=fkwargs.get("workspace_files") or [],
            tools=tools_set,
            derive_build_template="",
            audit_tag=None,
            task_prompt=fkwargs.get("prompt_template") or None,
            template="",
            template_command="",
            pipeline=inherited_pipeline,
            fused_roles=constituents_clean,
            common_spec_roles=f_common_specs,
            star_feedback_role_deps=f_star_fb_deps,
            params=f_params,
            dag_node=is_dag_node,
        )

    # Post-pass: propagate readonly file patterns from composite fused-role dependencies
    import dataclasses as _dc

    for rname, rdef in list(role_defs.items()):
        if rdef.fused_roles or rname in explicit_ro_roles:
            continue
        deps_all = (
            list(rdef.role_deps)
            + list(rdef.star_role_deps)
            + list(rdef.feedback_role_deps)
            + list(rdef.star_feedback_role_deps)
        )
        extra_ro: List[str] = []
        existing_ro = set(rdef.readonly_file_patterns)
        existing_wr = set(rdef.writable_file_patterns)
        for dep in deps_all:
            dname = dep.split(":")[-1]
            dep_def = role_defs.get(dname)
            if not dep_def or not dep_def.fused_roles:
                continue
            for cr in dep_def.fused_roles:
                cr_def = role_defs.get(cr)
                if not cr_def:
                    continue
                cr_pats = list(cr_def.src_patterns) or (
                    [cr_def.src_pattern] if cr_def.src_pattern else []
                )
                for dpat in cr_pats:
                    dd, dsfx, dext = _parse_pat_to_glob(dpat)
                    if dd and dext:
                        p = f"{dd}/*{dsfx}{dext}"
                        if p not in existing_ro and p not in existing_wr and p not in extra_ro:
                            extra_ro.append(p)
        if extra_ro:
            role_defs[rname] = _dc.replace(
                rdef,
                readonly_file_patterns=list(rdef.readonly_file_patterns) + extra_ro,
            )

    return role_defs


build_role_definitions = _build_role_definitions


def _cache_key(path: str, active_experiments: Optional[Set[str]] = None) -> str:
    exp_set = (
        active_experiments
        if active_experiments is not None
        else experiments.get_active_experiments()
    )
    return f"{path}::{','.join(sorted(exp_set))}"


def _load_roles_from_toml_file(
    toml_path: str,
    active_experiments: Optional[Set[str]] = None,
) -> Dict[str, roles.RoleDefinition]:
    """Parses role declarations from a TOML role configuration file."""
    if not os.path.isfile(toml_path):
        raise FileNotFoundError(
            f"{app_info.APP_TITLE} role definitions TOML file not found: {toml_path}"
        )
    with open(toml_path, "rb") as f:
        data = tomllib.load(f)
    raw_roles = data.get("roles", {})
    raw_fused = data.get("fused_roles", {})
    return _build_role_definitions(
        raw_roles, raw_fused=raw_fused, active_experiments=active_experiments
    )


def _load_roles_from_toml_bytes(
    data: bytes,
    active_experiments: Optional[Set[str]] = None,
) -> Dict[str, roles.RoleDefinition]:
    """Parses role declarations from raw TOML bytes."""
    parsed = tomllib.loads(data.decode("utf-8"))
    raw_roles = parsed.get("roles", {})
    raw_fused = parsed.get("fused_roles", {})
    return _build_role_definitions(
        raw_roles, raw_fused=raw_fused, active_experiments=active_experiments
    )


def _load_roles_from_zipapp(
    active_experiments: Optional[Set[str]] = None,
) -> Optional[Dict[str, roles.RoleDefinition]]:
    """Loads role definitions bundled inside an active runner zipapp or package resource."""
    zkey = _cache_key("_BUNDLED_ZIPAPP_ROLES", active_experiments)
    cached = _ROLE_CACHE.get(zkey)
    if cached:
        return cached[1]

    # 1. Try sys.argv[0] if it is a zipapp
    import sys

    if sys.argv and sys.argv[0] and os.path.isfile(sys.argv[0]):
        try:
            import zipfile

            if zipfile.is_zipfile(sys.argv[0]):
                with zipfile.ZipFile(sys.argv[0], "r") as zf:
                    cand_names = list(app_info.get_roles_filenames())
                    cand_names.extend(
                        [f"support/{r}" for r in app_info.get_roles_filenames()]
                    )
                    cand_names.extend(
                        [f"autofab_py/{r}" for r in app_info.get_roles_filenames()]
                    )
                    cand_names.extend(
                        [f"autofab_python/{r}" for r in app_info.get_roles_filenames()]
                    )
                    for cand in cand_names:
                        if cand in zf.namelist():
                            defs = _load_roles_from_toml_bytes(zf.read(cand))
                            _ROLE_CACHE["_BUNDLED_ZIPAPP_ROLES"] = (0.0, defs)
                            return defs
        except Exception:
            pass

    # 2. Try pkgutil / importlib resources
    try:
        import pkgutil

        for rname in app_info.get_roles_filenames():
            for pkg in ("support", "autofab_py", "autofab_python", "autofab"):
                try:
                    data = pkgutil.get_data(pkg, rname)
                    if data:
                        defs = _load_roles_from_toml_bytes(data)
                        _ROLE_CACHE["_BUNDLED_ZIPAPP_ROLES"] = (0.0, defs)
                        return defs
                except Exception:
                    pass
    except Exception:
        pass

    # 3. Try finding any zipapp in nearby bin/ directory
    try:
        curr = os.getcwd()
        for check_dir in (curr, os.path.dirname(curr)):
            bin_dir = os.path.join(check_dir, "bin")
            if os.path.isdir(bin_dir):
                import zipfile

                for tool_name in ("check_files", "submit", "get_work"):
                    tool_p = os.path.join(bin_dir, tool_name)
                    if os.path.isfile(tool_p) and zipfile.is_zipfile(tool_p):
                        with zipfile.ZipFile(tool_p, "r") as zf:
                            for rname in app_info.get_roles_filenames():
                                if rname in zf.namelist():
                                    defs = _load_roles_from_toml_bytes(zf.read(rname))
                                    _ROLE_CACHE["_BUNDLED_ZIPAPP_ROLES"] = (0.0, defs)
                                    return defs
    except Exception:
        pass

    return None


def _load_roles_from_build_file(
    build_file_path: str,
) -> Dict[str, roles.RoleDefinition]:
    """Parses role declarations from a repository build file."""
    if not os.path.isfile(build_file_path):
        raise FileNotFoundError(
            f"{app_info.APP_TITLE} role definition build file not found: {build_file_path}"
        )

    with open(build_file_path, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=build_file_path)

    env: Dict[str, Any] = {}
    raw_roles: Dict[str, Dict[str, Any]] = {}

    def _eval_node(node: ast.AST) -> Any:
        if isinstance(node, ast.Constant):
            return node.value
        elif isinstance(node, ast.List):
            return [_eval_node(el) for el in node.elts]
        elif isinstance(node, ast.Tuple):
            return tuple(_eval_node(el) for el in node.elts)
        elif isinstance(node, ast.Dict):
            return {
                _eval_node(k): _eval_node(v)
                for k, v in zip(node.keys, node.values)
                if k is not None
            }
        elif isinstance(node, ast.Name):
            if node.id in env:
                return env[node.id]
            elif node.id == "True":
                return True
            elif node.id == "False":
                return False
            elif node.id == "None":
                return None
            raise ValueError(f"Undefined identifier in {build_file_path}: {node.id}")
        raise ValueError(
            f"Unsupported AST node type in {build_file_path}: {type(node).__name__}"
        )

    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    env[target.id] = _eval_node(stmt.value)
        elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            func = stmt.value.func
            is_define_role = (
                isinstance(func, ast.Name) and func.id == "define_role"
            ) or (isinstance(func, ast.Attribute) and func.attr == "define_role")
            if is_define_role:
                kwargs: Dict[str, Any] = {}
                for kw in stmt.value.keywords:
                    if kw.arg:
                        kwargs[kw.arg] = _eval_node(kw.value)
                role_name = kwargs.get("name")
                if not role_name or not isinstance(role_name, str):
                    raise ValueError(
                        f"define_role in {build_file_path} missing required 'name' argument"
                    )
                raw_roles[role_name] = kwargs

    return _build_role_definitions(raw_roles)


def _normalize_role_identifier(role_name_or_address: str) -> str:
    """Normalizes a role name or package-qualified role address into a canonical role name."""
    cleaned = role_name_or_address.strip()
    if ":" in cleaned:
        cleaned = cleaned.split(":")[-1]
    return cleaned.strip("/").lower()


def _normalize_dir_scope(root: str, dir_scope: str) -> Tuple[str, str]:
    """Returns (scope_dir_abs, scope_dir_rel)."""
    if os.path.isabs(dir_scope):
        scope_dir = os.path.abspath(dir_scope)
        try:
            scope_rel = os.path.relpath(scope_dir, root)
        except ValueError:
            scope_rel = os.path.basename(scope_dir)
    else:
        scope_rel = dir_scope.strip("/\\")
        scope_dir = os.path.abspath(os.path.join(root, scope_rel))
    return scope_dir, scope_rel


def _find_methodology_for_scope(root: str, dir_scope: str) -> Optional[str]:
    """Finds methodology binding from autofab.toml within dir_scope or upward."""
    if not dir_scope:
        return None
    scope_dir, _ = _normalize_dir_scope(root, dir_scope)
    root_abs = os.path.abspath(root)

    for fname in app_info.get_config_filenames():
        cand = os.path.join(scope_dir, fname)
        if os.path.isfile(cand):
            try:
                with open(cand, "rb") as f:
                    data = tomllib.load(f)
                meth = data.get("methodology")
                if meth and isinstance(meth, str):
                    return meth.strip()
            except (OSError, tomllib.TOMLDecodeError):
                pass

    if os.path.isdir(scope_dir):
        try:
            for entry in os.listdir(scope_dir):
                sub = os.path.join(scope_dir, entry)
                if os.path.isdir(sub) and not entry.startswith((".", "bazel-", "venv")):
                    for fname in app_info.get_config_filenames():
                        sub_cand = os.path.join(sub, fname)
                        if os.path.isfile(sub_cand):
                            try:
                                with open(sub_cand, "rb") as f:
                                    data = tomllib.load(f)
                                meth = data.get("methodology")
                                if meth and isinstance(meth, str):
                                    return meth.strip()
                            except (OSError, tomllib.TOMLDecodeError):
                                pass
        except OSError:
            pass

    curr = os.path.abspath(scope_dir)
    while curr and curr.startswith(root_abs) and curr != root_abs:
        for fname in app_info.get_config_filenames():
            cand = os.path.join(curr, fname)
            if os.path.isfile(cand):
                try:
                    with open(cand, "rb") as f:
                        data = tomllib.load(f)
                    meth = data.get("methodology")
                    if meth and isinstance(meth, str):
                        return meth.strip()
                except (OSError, tomllib.TOMLDecodeError):
                    pass
        curr_parent = os.path.dirname(curr)
        if curr == curr_parent:
            break
        curr = curr_parent

    return None


def _find_pipeline_for_scope(root: str, dir_scope: str) -> Optional[str]:
    """Finds pipeline binding from active flight metadata or autofab.toml within dir_scope or upward."""
    if not dir_scope:
        return None

    if "#" in dir_scope:
        role_part = dir_scope.split("#", 1)[1].strip().lower()
        if "pretense" in role_part:
            return "pretense"
        dir_scope = dir_scope.split("#", 1)[0].strip()

    scope_dir, scope_rel = _normalize_dir_scope(root, dir_scope)
    root_abs = os.path.abspath(root)

    # Check active flight metadata if present
    for mdir in app_info.get_state_dir_names():
        flight_file = os.path.join(root, mdir, "active_flight.json")
        if os.path.isfile(flight_file):
            try:
                with open(flight_file, "r", encoding="utf-8") as f:
                    fdata = json.load(f)
                flight_scope = str(fdata.get("flight_scope", "")).strip("/\\")
                if flight_scope and (
                    flight_scope == scope_rel
                    or flight_scope == os.path.basename(scope_dir)
                ):
                    if fdata.get("pipeline"):
                        return str(fdata.get("pipeline")).strip().lower()
                    if fdata.get("pretense") or "pretense" in str(
                        fdata.get("flight_id", "")
                    ):
                        return "pretense"
            except Exception:
                pass

    for fname in app_info.get_config_filenames():
        cand = os.path.join(scope_dir, fname)
        if os.path.isfile(cand):
            try:
                with open(cand, "rb") as f:
                    data = tomllib.load(f)
                pipe = data.get("pipeline")
                if pipe and isinstance(pipe, str):
                    return pipe.strip().lower()
            except (OSError, tomllib.TOMLDecodeError):
                pass

    if os.path.isdir(scope_dir):
        try:
            for entry in os.listdir(scope_dir):
                sub = os.path.join(scope_dir, entry)
                if os.path.isdir(sub) and not entry.startswith((".", "bazel-", "venv")):
                    for fname in app_info.get_config_filenames():
                        sub_cand = os.path.join(sub, fname)
                        if os.path.isfile(sub_cand):
                            try:
                                with open(sub_cand, "rb") as f:
                                    data = tomllib.load(f)
                                pipe = data.get("pipeline")
                                if pipe and isinstance(pipe, str):
                                    return pipe.strip().lower()
                            except (OSError, tomllib.TOMLDecodeError):
                                pass
        except OSError:
            pass

    curr = os.path.abspath(scope_dir)
    while curr and curr.startswith(root_abs) and curr != root_abs:
        for fname in app_info.get_config_filenames():
            cand = os.path.join(curr, fname)
            if os.path.isfile(cand):
                try:
                    with open(cand, "rb") as f:
                        data = tomllib.load(f)
                    pipe = data.get("pipeline")
                    if pipe and isinstance(pipe, str):
                        return pipe.strip().lower()
                except (OSError, tomllib.TOMLDecodeError):
                    pass
        curr_parent = os.path.dirname(curr)
        if curr == curr_parent:
            break
        curr = curr_parent

    return None


def _load_roles_from_methodology(
    root: str,
    methodology: str,
    active_experiments: Optional[Set[str]] = None,
) -> Optional[Dict[str, roles.RoleDefinition]]:
    """Loads role definitions from a bound methodology string (e.g. '//autofab_py')."""
    if methodology.startswith("//") or methodology.startswith("./"):
        rel_pkg = methodology.lstrip("./").lstrip("/")
        pkg_dir = os.path.join(root, rel_pkg)
        for rname in app_info.get_roles_filenames():
            cand = os.path.join(pkg_dir, rname)
            if os.path.isfile(cand):
                mtime = os.path.getmtime(cand)
                ckey = _cache_key(cand, active_experiments)
                cached = _ROLE_CACHE.get(ckey)
                if cached and cached[0] == mtime:
                    return cached[1]
                defs = _load_roles_from_toml_file(
                    cand, active_experiments=active_experiments
                )
                _ROLE_CACHE[ckey] = (mtime, defs)
                return defs
        cand_b = os.path.join(pkg_dir, "BUILD.bazel")
        if os.path.isfile(cand_b):
            try:
                defs = _load_roles_from_build_file(cand_b)
                if defs:
                    return defs
            except (ValueError, OSError):
                pass
    else:
        pkg_name = methodology.replace("-", "_")
        for rname in app_info.get_roles_filenames():
            try:
                import importlib.resources

                files = importlib.resources.files(pkg_name)
                cand = str(files.joinpath(rname))
                if os.path.isfile(cand):
                    return _load_roles_from_toml_file(
                        cand, active_experiments=active_experiments
                    )
            except (ImportError, TypeError, OSError):
                pass
            cand = os.path.join(root, methodology, rname)
            if os.path.isfile(cand):
                return _load_roles_from_toml_file(
                    cand, active_experiments=active_experiments
                )

    # Fallback to bundled zipapp if methodology manifest not found on disk
    bundled = _load_roles_from_zipapp(active_experiments=active_experiments)
    if bundled:
        return bundled
    return None


# Contract: Realizes roles.RoleResolver singleton.
@singleton
class RoleResolver(roles.RoleResolver):
    """Realizes role configuration resolution and constraint verification."""


    def _get_roles(
        self,
        repo_root: Optional[str] = None,
        active_experiments: Optional[Set[str]] = None,
    ) -> Dict[str, roles.RoleDefinition]:
        """Parses role declarations from repository role configuration files or build files."""
        root = _discover_root(repo_root)

        roots_to_try = [root]
        for r in roots_to_try:
            for rname in app_info.get_roles_filenames():
                cand = os.path.join(r, rname)
                if os.path.isfile(cand):
                    mtime = os.path.getmtime(cand)
                    ckey = _cache_key(cand, active_experiments)
                    cached = _ROLE_CACHE.get(ckey)
                    if cached and cached[0] == mtime:
                        return cached[1]
                    defs = _load_roles_from_toml_file(
                        cand, active_experiments=active_experiments
                    )
                    _ROLE_CACHE[ckey] = (mtime, defs)
                    return defs

            if os.path.isdir(r):
                try:
                    for entry in os.listdir(r):
                        pkg_dir = os.path.join(r, entry)
                        if os.path.isdir(pkg_dir) and not entry.startswith(
                            (".", "bazel-", "venv")
                        ):
                            for rname in app_info.get_roles_filenames():
                                cand = os.path.join(pkg_dir, rname)
                                if os.path.isfile(cand):
                                    mtime = os.path.getmtime(cand)
                                    ckey = _cache_key(cand, active_experiments)
                                    cached = _ROLE_CACHE.get(ckey)
                                    if cached and cached[0] == mtime:
                                        return cached[1]
                                    defs = _load_roles_from_toml_file(
                                        cand, active_experiments=active_experiments
                                    )
                                    _ROLE_CACHE[ckey] = (mtime, defs)
                                    return defs
                except OSError:
                    pass

            cand = os.path.join(r, "BUILD.bazel")
            if os.path.isfile(cand):
                try:
                    defs = _load_roles_from_build_file(cand)
                    if defs:
                        return defs
                except (ValueError, OSError):
                    pass

            if os.path.isdir(r):
                try:
                    for entry in os.listdir(r):
                        pkg_dir = os.path.join(r, entry)
                        if os.path.isdir(pkg_dir) and not entry.startswith(
                            (".", "bazel-", "venv")
                        ):
                            cand = os.path.join(pkg_dir, "BUILD.bazel")
                            if os.path.isfile(cand):
                                try:
                                    defs = _load_roles_from_build_file(cand)
                                    if defs:
                                        return defs
                                except (ValueError, OSError):
                                    pass
                except OSError:
                    pass

        # Decoupled tool execution: load from zipapp bundle or in-memory cache
        bundled = _load_roles_from_zipapp(active_experiments=active_experiments)
        if bundled:
            return bundled

        raise FileNotFoundError(
            f"Autofab role definitions file (autofab_roles.toml) not found under: '{root}'"
        )

    def _with_role_address(
        self, base: roles.RoleDefinition, role_address: str
    ) -> roles.RoleDefinition:
        """Returns a role definition carrying its resolved qualified role address."""
        return roles.RoleDefinition(
            role_name=base.role_name,
            guide_path=base.guide_path,
            writable_file_patterns=base.writable_file_patterns,
            readonly_file_patterns=base.readonly_file_patterns,
            feedback_role_deps=base.feedback_role_deps,
            src_pattern=base.src_pattern,
            src_patterns=base.src_patterns,
            role_deps=base.role_deps,
            star_role_deps=base.star_role_deps,
            silent_role_deps=base.silent_role_deps,
            stub_role_deps=base.stub_role_deps,
            silent_cross_role_deps=base.silent_cross_role_deps,
            active_component_types=base.active_component_types,
            verify_template=base.verify_template,
            verification_success_message=base.verification_success_message,
            persona=base.persona,
            workspace_files=base.workspace_files,
            tools=base.tools,
            derive_build_template=base.derive_build_template,
            role_address=role_address,
            audit_tag=base.audit_tag,
            task_prompt=base.task_prompt,
            template=base.template,
            template_command=base.template_command,
            pipeline=base.pipeline,
            fused_roles=base.fused_roles,
            common_spec_roles=base.common_spec_roles,
            star_feedback_role_deps=base.star_feedback_role_deps,
        )

    # Contract: Resolves role configuration matching declared roles or addressed packages.
    def resolve_role_definition(
        self,
        role_name_or_address: str,
        repo_root: Optional[str] = None,
        dir_scope: Optional[str] = None,
    ) -> roles.RoleDefinition:
        """Resolves a role configuration matching declared roles or addressed packages."""
        root = _discover_root(repo_root)
        active_exps = experiments.get_experiments_for_scope(root, dir_scope)

        clean_addr = role_name_or_address.strip()
        # Contract: Package-qualified role address resolution from addressed package.
        if (
            clean_addr.startswith("//")
            or clean_addr.startswith("./")
            or (":" in clean_addr and not clean_addr.startswith(":"))
        ):
            pkg_part, role_part = clean_addr.split(":", 1)
            target_role = role_part.strip().lower()
            meth_defs = _load_roles_from_methodology(
                root, pkg_part, active_experiments=active_exps
            )
            if meth_defs and target_role in meth_defs:
                base = meth_defs[target_role]
                return self._with_role_address(base, role_name_or_address)

        clean = _normalize_role_identifier(role_name_or_address)

        # Contract: Resolves role definition from methodology bound to dir_scope when specified.
        if dir_scope:
            meth = _find_methodology_for_scope(root, dir_scope)
            if meth:
                scope_roles = _load_roles_from_methodology(
                    root, meth, active_experiments=active_exps
                )
                if scope_roles:
                    if clean in scope_roles:
                        return scope_roles[clean]
                    raise KeyError(
                        f"Unknown {app_info.APP_NAME} role: '{clean}'. Declared roles: {sorted(scope_roles.keys())}"
                    )

        all_roles = self._get_roles(repo_root, active_experiments=active_exps)
        # Contract: Postcondition - WHEN the queried role is undeclared, MUST raise KeyError.
        if clean not in all_roles:
            raise KeyError(
                f"Unknown {app_info.APP_NAME} role: '{clean}'. Declared roles: {sorted(all_roles.keys())}"
            )
        base = all_roles[clean]
        if ":" in role_name_or_address and base.role_address is None:
            return self._with_role_address(base, role_name_or_address)
        return base

    # Contract: Loads and resolves all role definitions declared in repository or bound methodology.
    def list_roles(
        self,
        repo_root: Optional[str] = None,
        dir_scope: Optional[str] = None,
    ) -> Sequence[roles.RoleDefinition]:
        """Loads and resolves all role definitions declared in the repository."""
        root = _discover_root(repo_root)
        active_exps = experiments.get_experiments_for_scope(root, dir_scope)
        resolved_roles: Sequence[roles.RoleDefinition]
        if dir_scope:
            meth = _find_methodology_for_scope(root, dir_scope)
            if meth:
                scope_roles = _load_roles_from_methodology(
                    root, meth, active_experiments=active_exps
                )
                if scope_roles:
                    resolved_roles = list(scope_roles.values())
                else:
                    all_roles = self._get_roles(
                        repo_root, active_experiments=active_exps
                    )
                    resolved_roles = list(all_roles.values())
            else:
                all_roles = self._get_roles(
                    repo_root, active_experiments=active_exps
                )
                resolved_roles = list(all_roles.values())

            active_pipeline = _find_pipeline_for_scope(root, dir_scope) or "standard"
            if active_pipeline == "combined":
                return [
                    r
                    for r in resolved_roles
                    if (not r.fused_roles or r.dag_node)
                    and r.pipeline not in ("__constituent__", "__abstract__")
                    and (
                        r.pipeline is None
                        or r.pipeline == ""
                        or any(
                            p.strip() in ("standard", "pretense", "combined")
                            for p in r.pipeline.split(",")
                        )
                    )
                ]
            return [
                r
                for r in resolved_roles
                if (not r.fused_roles or r.dag_node)
                and r.pipeline not in ("__constituent__", "__abstract__")
                and (
                    r.pipeline is None
                    or r.pipeline == ""
                    or active_pipeline in [p.strip() for p in r.pipeline.split(",")]
                )
            ]

        all_roles = self._get_roles(repo_root, active_experiments=active_exps)
        return [
            r
            for r in all_roles.values()
            if (not r.fused_roles or r.dag_node)
            and r.pipeline not in ("__constituent__", "__abstract__")
        ]


# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-26T20:38:00Z
# LAST_CHANGED: 2026-11-04T10:33:00Z
# CHANGE: Default active pipeline to standard when no pipeline is explicitly configured
# SPEC_QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---
# LAST_CHANGED: 2026-11-03T09:10:00Z
# CHANGE: Remove pretense2 active pipeline handling
# COVERAGE_AUDIT: 2026-10-15T17:42:47Z
# QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---

__initialize__ = auto_initialize()
_initialize_ = __initialize__
