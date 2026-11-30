#!/usr/bin/env python3
"""lib_lint.py — maintain a module's pyright_library BUILD entry.

Usage: lib_lint.py <BUILD.bazel> <module.py> [--deps dep1,dep2,...]

Fixes (idempotent, add-only):
  - creates the BUILD file when it does not exist (load statement included),
  - adds the pyright load statement when missing,
  - adds the pyright_library target when missing,
  - adds any missing pyright_deps (existing entries are left in place).

The expected pyright_deps are the spec-graph-derived module names passed via
--deps (the module names corresponding to the spec's module_deps) plus the
transitive closure of the module's sibling imports: pyright must resolve
every module the target's files import, directly or transitively.
Exits 0 when the BUILD entry is maintained; exits 1 on unexpected errors.
"""

from __future__ import annotations
import argparse
import ast
import os
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_lint_common import (
    AUTO_INIT_END,
    AUTO_INIT_START,
    build_module_resolution_map,
    compute_allowed_spec_deps,
    compute_lib_derived_info,
    check_asm_structure,
    check_dataclass_stubs,
    check_no_frozen_exceptions,
    check_no_stubs,
    check_dead_code,
    check_exception_eating,
    check_framework_imports,
    check_impl_imports,
    check_singleton_registration,
    check_lib_structure,
    check_public_functions,
    check_public_types,
    check_sibling_imports,
    check_cross_part_imports,
    check_signature_alignment,
    check_no_relative_parent_imports,
    check_syntax,
    extract_asm_constituents,
    check_type_ignore,
    check_no_pragma_no_cover,
    check_no_broad_exception_pragma,
    check_undeclared_imports,
    ensure_load,
    ensure_pip_load,
    ensure_target,
    extract_target_pyright_deps,
    find_spec_pyi,
    load_line,
    local_imports,
    maintain_impl_lifecycle,
    module_file,
    module_stem,
    package_of,
    parse_dependency_header,
    parse_package_build_dependencies,
    parse_pyi_dependencies,
    parse_spec_build_dependencies,
    parse_targets_by_rule,
    read_text,
    rewrite_lib_imports,
    strip_do_not_edit_markers,
    transitive_closure,
    write_text,
)

RULE = "pyright_library"


def generate_asm_content(
    dir_name: str, raw_deps: list[str], spec_file: str | None = None
) -> str:
    lines = [
        "from __future__ import annotations",
        "from typing import Optional",
        "from support.lib.lifecycle import LifecycleRegistry",
    ]
    dep_stems = [
        d.split(":")[-1]
        for d in raw_deps
        if d.split(":")[-1].endswith("_impl") or d.split(":")[-1].endswith("_asm")
    ]
    if spec_file:
        for c in extract_asm_constituents(spec_file):
            if c not in dep_stems:
                dep_stems.append(c)

    parts_dir: str | None = None
    scope_name = ""
    curr_d = os.path.abspath(dir_name)
    while curr_d and curr_d != os.path.dirname(curr_d):
        if os.path.basename(curr_d) == "parts":
            parts_dir = curr_d
            parent_d = os.path.dirname(curr_d)
            scope_name = os.path.basename(parent_d)
            break
        curr_d = os.path.dirname(curr_d)

    low_dir = os.path.join(os.path.dirname(os.path.abspath(dir_name)), "low")

    for dep in sorted(dep_stems):
        if os.path.isfile(os.path.join(dir_name, f"{dep}.py")) or os.path.isfile(
            os.path.join(low_dir, f"{dep}.pyi")
        ):
            lines.append(f"from . import {dep}")
        else:
            found = False
            if parts_dir and os.path.isdir(parts_dir):
                for p in list(Path(parts_dir).glob(f"*/lib/{dep}.py")) + list(
                    Path(parts_dir).glob(f"*/low/{dep}.pyi")
                ):
                    domain = p.parent.parent.name
                    resolved_scope = scope_name or (
                        Path(parts_dir).parent.name
                        if Path(parts_dir).name == "parts"
                        else Path(parts_dir).name
                    )
                    import_pfx = (
                        f"{resolved_scope}.parts.{domain}.lib"
                        if resolved_scope
                        else f".{dep}"
                    )
                    lines.append(
                        f"from {import_pfx} import {dep}"
                        if resolved_scope
                        else f"from . import {dep}"
                    )
                    found = True
                    break
            if not found:
                lines.append(f"from . import {dep}")
    lines.append("")
    lines.append("CONSTITUENTS = (")
    for dep in sorted(dep_stems):
        lines.append(f"    {dep},")
    lines.append(")")
    lines.append("")
    lines.append(
        "def __initialize__(registry: Optional[LifecycleRegistry] = None) -> None:"
    )
    lines.append("    for mod in CONSTITUENTS:")
    lines.append("        mod.__initialize__(registry)")
    lines.append("")
    lines.append("_initialize_ = __initialize__")
    lines.append("")
    return "\n".join(lines)


def is_uninitialized_module(content: str) -> bool:
    stripped = content.strip()
    if not stripped:
        return True
    if "<TargetClass>" in content:
        return True
    try:
        tree = ast.parse(content)
        classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
        funcs = [
            n
            for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and n.name != "__initialize__"
        ]
        variables = [
            n
            for n in tree.body
            if isinstance(n, ast.Assign)
            or (isinstance(n, ast.AnnAssign) and n.value is not None)
        ]
        for n in tree.body:
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name) and t.id == "CONSTITUENTS":
                        if (
                            isinstance(n.value, (ast.Tuple, ast.List))
                            and not n.value.elts
                        ):
                            return True
        if not classes and not funcs and not variables:
            return True
    except SyntaxError:
        if "<" in content and ">" in content:
            return True
    return False


def generate_lib_skeleton(
    pyi_path: str, stem: str, parts_base: str | None = None
) -> str:
    with open(pyi_path, "r", encoding="utf-8") as f:
        pyi_content = f.read()
    tree = ast.parse(pyi_content, filename=pyi_path)

    is_impl = stem.endswith("_impl")
    lines: list[str] = [
        "from __future__ import annotations",
    ]

    typing_names: set[str] = set()
    has_dataclass = False

    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            if node.module == "typing":
                for alias in node.names:
                    typing_names.add(alias.name)
        elif isinstance(node, ast.ClassDef):
            for dec in node.decorator_list:
                dec_name = None
                if isinstance(dec, ast.Name):
                    dec_name = dec.id
                elif isinstance(dec, ast.Attribute):
                    dec_name = dec.attr
                elif isinstance(dec, ast.Call):
                    if isinstance(dec.func, ast.Name):
                        dec_name = dec.func.id
                    elif isinstance(dec.func, ast.Attribute):
                        dec_name = dec.func.attr
                if dec_name in ("data_type", "dataclass"):
                    has_dataclass = True

    if is_impl:
        typing_names.add("Optional")

    if not is_impl and any(
        isinstance(node, ast.ClassDef)
        and any(
            (isinstance(b, ast.Name) and b.id == "Protocol")
            or (isinstance(b, ast.Attribute) and b.attr == "Protocol")
            for b in node.bases
        )
        for node in tree.body
    ):
        typing_names.add("Protocol")

    if typing_names:
        lines.append(f"from typing import {', '.join(sorted(typing_names))}")
    if has_dataclass:
        if "field(" in pyi_content or "field:" in pyi_content:
            lines.append("from dataclasses import dataclass, field")
        else:
            lines.append("from dataclasses import dataclass")
    tier_names: set[str] = set()
    if is_impl:
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for d in node.decorator_list:
                    if (
                        isinstance(d, ast.Call)
                        and getattr(d.func, "id", None) == "singleton_type"
                    ):
                        if (
                            d.args
                            and isinstance(d.args[0], ast.Constant)
                            and isinstance(d.args[0].value, str)
                        ):
                            t_val = d.args[0].value
                            if t_val != "system":
                                tier_names.add(t_val)

    if "LifecycleTier" in pyi_content or any(
        "ChildTierOf" in ast.unparse(n) for n in tree.body
    ):
        lines.append("from support.lib.lifecycle import LifecycleTier, system")
    elif is_impl:
        lines.append(
            "from support.lib.lifecycle import LifecycleRegistry, Singleton, get_default_registry, get_singleton, system"
        )
    else:
        lifecycle_imports: set[str] = set()
        if "Singleton" in pyi_content or "InTier" in pyi_content:
            lifecycle_imports.add("Singleton")
        if "SystemTier" in pyi_content:
            lifecycle_imports.add("SystemTier")
        if "LifecycleTier" in pyi_content:
            lifecycle_imports.add("LifecycleTier")
        if "system" in pyi_content:
            lifecycle_imports.add("system")
        if lifecycle_imports:
            lines.append(
                f"from support.lib.lifecycle import {', '.join(sorted(lifecycle_imports))}"
            )

    abs_pyi = os.path.abspath(pyi_path)
    parts_split = abs_pyi.split(os.sep)
    base_pkg = ""
    parts_base_dir = ""
    current_part = ""
    if "parts" in parts_split:
        idx = parts_split.index("parts")
        if idx > 0 and parts_split[idx - 1]:
            base_pkg = parts_split[idx - 1]
        parts_base_dir = os.sep.join(parts_split[: idx + 1])
        if idx + 1 < len(parts_split):
            current_part = parts_split[idx + 1]
    if not base_pkg and parts_base:
        base_pkg = parts_base

    part_mod_map: dict[str, str] = {}
    if parts_base_dir and os.path.isdir(parts_base_dir):
        try:
            for p in os.listdir(parts_base_dir):
                p_dir = os.path.join(parts_base_dir, p)
                if not os.path.isdir(p_dir) or p.startswith("."):
                    continue
                for sub in os.listdir(p_dir):
                    s_dir = os.path.join(p_dir, sub)
                    if os.path.isdir(s_dir) and not sub.startswith("."):
                        try:
                            for f in os.listdir(s_dir):
                                if f.endswith(".py") or f.endswith(".pyi"):
                                    mod_stem = f.rsplit(".", 1)[0]
                                    if mod_stem not in part_mod_map:
                                        part_mod_map[mod_stem] = p
                        except OSError:
                            pass
        except OSError:
            pass

    if is_impl and tier_names:
        for t_name in sorted(tier_names):
            resolved_domain = part_mod_map.get(t_name, "")
            if resolved_domain:
                import_pfx = (
                    f"{base_pkg}.parts.{resolved_domain}.lib.{t_name}"
                    if base_pkg
                    else f".{t_name}"
                )
                lines.append(
                    f"from {import_pfx} import {t_name}"
                    if base_pkg
                    else f"from . import {t_name}"
                )
            else:
                import_pfx = (
                    f"{base_pkg}.parts.{t_name}.lib.{t_name}"
                    if base_pkg
                    else f".{t_name}"
                )
                lines.append(
                    f"from {import_pfx} import {t_name}"
                    if base_pkg
                    else f"from . import {t_name}"
                )

    dep_imports: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                if mod.endswith("_ext") or mod.split(".")[0] in (
                    "typing",
                    "dataclasses",
                    "support",
                    "framework",
                    "lifecycle",
                ):
                    continue
                if ".grounding." in mod:
                    mod = mod.replace(".grounding.", ".lib.")
                elif mod.endswith(".grounding"):
                    mod = mod[:-10] + ".lib"
                elif (
                    mod not in ("pretense", "hypothesis", "unittest")
                    and mod in part_mod_map
                ):
                    target_p = part_mod_map[mod]
                    if target_p == current_part:
                        dep_imports.append(f"from . import {mod}")
                        continue
                    else:
                        mod_import = (
                            f"from {base_pkg}.parts.{target_p}.lib import {mod}"
                            if base_pkg
                            else f"from .{target_p}.lib import {mod}"
                        )
                        if alias.asname:
                            dep_imports.append(f"{mod_import} as {alias.asname}")
                        else:
                            dep_imports.append(mod_import)
                        continue
                if alias.asname:
                    dep_imports.append(f"import {mod} as {alias.asname}")
                else:
                    dep_imports.append(f"import {mod}")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "__future__" or mod.split(".")[0] in (
                "typing",
                "dataclasses",
                "support",
                "framework",
                "lifecycle",
            ):
                continue
            filtered_names = [
                alias for alias in node.names if not alias.name.endswith("_ext")
            ]
            if not filtered_names:
                continue
            if node.level > 0:
                names_str = ", ".join(
                    f"{a.name} as {a.asname}" if a.asname else a.name
                    for a in filtered_names
                )
                dep_imports.append(f"from . import {names_str}")
            elif mod.endswith(".grounding"):
                lib_pkg = mod[:-10] + ".lib"
                names_str = ", ".join(
                    f"{a.name} as {a.asname}" if a.asname else a.name
                    for a in filtered_names
                )
                dep_imports.append(f"from {lib_pkg} import {names_str}")
            elif ".grounding." in mod:
                lib_pkg = mod.replace(".grounding.", ".lib.")
                names_str = ", ".join(
                    f"{a.name} as {a.asname}" if a.asname else a.name
                    for a in filtered_names
                )
                dep_imports.append(f"from {lib_pkg} import {names_str}")
            elif (
                mod not in ("pretense", "hypothesis", "unittest")
                and mod in part_mod_map
            ):
                target_p = part_mod_map[mod]
                names_str = ", ".join(
                    f"{a.name} as {a.asname}" if a.asname else a.name
                    for a in filtered_names
                )
                if target_p == current_part:
                    dep_imports.append(f"from .{mod} import {names_str}")
                else:
                    prefix = (
                        f"from {base_pkg}.parts.{target_p}.lib.{mod}"
                        if base_pkg
                        else f"from .{target_p}.lib.{mod}"
                    )
                    dep_imports.append(f"{prefix} import {names_str}")
            else:
                names_str = ", ".join(
                    f"{a.name} as {a.asname}" if a.asname else a.name
                    for a in filtered_names
                )
                dep_imports.append(f"from {mod} import {names_str}")

    if is_impl:
        dep_imports.append("from support.lib.lifecycle import get_singleton, singleton")

    for imp in sorted(set(dep_imports)):
        lines.append(imp)

    pyi_basename = os.path.basename(pyi_path)
    lines.append("")
    lines.append(f"# Requirements specified in {pyi_basename}")
    lines.append("")

    singleton_classes: list[tuple[str, list[str], str]] = []

    for node in tree.body:
        if hasattr(ast, "TypeAlias") and isinstance(node, ast.TypeAlias):
            lines.append(ast.unparse(node))
            lines.append("")
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            lines.append(ast.unparse(node))
            lines.append("")
        elif isinstance(node, ast.ClassDef):
            cls_name = node.name
            dec_names: set[str] = set()
            tier_val = "system"
            has_explicit_dataclass = False
            has_init_false = False
            for dec in node.decorator_list:
                if isinstance(dec, ast.Name):
                    dec_names.add(dec.id)
                    if dec.id == "dataclass":
                        has_explicit_dataclass = True
                elif isinstance(dec, ast.Attribute):
                    dec_names.add(dec.attr)
                    if dec.attr == "dataclass":
                        has_explicit_dataclass = True
                elif isinstance(dec, ast.Call):
                    fn_name = (
                        dec.func.id
                        if isinstance(dec.func, ast.Name)
                        else getattr(dec.func, "attr", "")
                    )
                    dec_names.add(fn_name)
                    if fn_name == "dataclass":
                        has_explicit_dataclass = True
                        for kw in dec.keywords:
                            if (
                                kw.arg == "init"
                                and isinstance(kw.value, ast.Constant)
                                and kw.value.value is False
                            ):
                                has_init_false = True
                    elif fn_name == "singleton_type" and dec.args:
                        arg0 = dec.args[0]
                        if isinstance(arg0, ast.Constant) and isinstance(
                            arg0.value, str
                        ):
                            tier_val = arg0.value

            is_dc = has_explicit_dataclass or "data_type" in dec_names
            is_proto = "poly_type" in dec_names or any(
                (isinstance(b, ast.Name) and b.id == "Protocol")
                or (isinstance(b, ast.Attribute) and b.attr == "Protocol")
                for b in node.bases
            )
            is_enum = any(
                (isinstance(b, ast.Name) and b.id in ("Enum", "IntEnum", "StrEnum", "Flag", "IntFlag"))
                or (isinstance(b, ast.Attribute) and b.attr in ("Enum", "IntEnum", "StrEnum", "Flag", "IntFlag"))
                for b in node.bases
            )
            is_exc = any(
                (isinstance(b, ast.Name) and b.id.endswith(("Error", "Exception")))
                or (isinstance(b, ast.Attribute) and b.attr.endswith(("Error", "Exception")))
                for b in node.bases
            )
            is_cls_singleton = (is_impl and not is_enum and not is_exc) or "singleton_type" in dec_names

            base_strs = [
                ast.unparse(b)
                for b in node.bases
                if ast.unparse(b) not in ("data_type",)
            ]

            if is_impl and is_cls_singleton:
                reg_bases = [
                    b
                    for b in base_strs
                    if not b.startswith(
                        (
                            "Singleton",
                            "lifecycle.Singleton",
                            "InTier",
                            "lifecycle.InTier",
                        )
                    )
                    and b not in ("object", "Protocol")
                ]
                singleton_classes.append(
                    (
                        cls_name,
                        reg_bases,
                        tier_val,
                    )
                )

            type_params_formatted = ""
            if hasattr(node, "type_params") and node.type_params:
                tps = [ast.unparse(tp) for tp in node.type_params]
                type_params_formatted = f"[{', '.join(tps)}]"

            bases_formatted = f"({', '.join(base_strs)})" if base_strs else ""

            fields: list[str] = []
            dc_methods: list[Any] = []
            if is_dc:
                for item in node.body:
                    if isinstance(item, ast.AnnAssign):
                        fields.append(ast.unparse(item))
                    elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if item.name == "__init__":
                            if has_init_false:
                                dc_methods.append(item)
                            elif not fields:
                                num_args = len(item.args.args)
                                num_defaults = len(item.args.defaults)
                                defaults_offset = num_args - num_defaults
                                for i, arg in enumerate(item.args.args):
                                    if arg.arg == "self":
                                        continue
                                    ann = (
                                        ast.unparse(arg.annotation)
                                        if arg.annotation
                                        else "Any"
                                    )
                                    if i >= defaults_offset:
                                        def_node = item.args.defaults[
                                            i - defaults_offset
                                        ]
                                        def_str = ast.unparse(def_node)
                                        fields.append(f"{arg.arg}: {ann} = {def_str}")
                                    else:
                                        fields.append(f"{arg.arg}: {ann}")
                        else:
                            dc_methods.append(item)

            if is_dc and (has_explicit_dataclass or fields or not base_strs):
                if has_init_false:
                    lines.append("@dataclass(frozen=True, init=False)")
                else:
                    lines.append("@dataclass(frozen=True)")
                lines.append(
                    f"class {cls_name}{type_params_formatted}{bases_formatted}:"
                )
                lines.append(f"    # TODO_{cls_name}_body")
                if fields:
                    for f_line in fields:
                        lines.append(f"    {f_line}")
                elif not dc_methods:
                    lines.append("    pass")
                if dc_methods:
                    lines.append("")
                    for item in dc_methods:
                        is_prop = any(
                            (isinstance(d, ast.Name) and d.id == "property")
                            or (isinstance(d, ast.Attribute) and d.attr == "property")
                            for d in item.decorator_list
                        )
                        if is_prop:
                            lines.append("    @property")
                        args_str = ast.unparse(item.args)
                        ret_str = (
                            f" -> {ast.unparse(item.returns)}" if item.returns else ""
                        )
                        lines.append(f"    def {item.name}({args_str}){ret_str}:")
                        lines.append(f"        # TODO_{item.name}_body")
                        if cls_name == "IdentityParameterType":
                            if item.name in ("actual_type", "wire_type"):
                                lines.append("        return self.target_type")
                            elif item.name == "convert":
                                lines.append("        return wire_value")
                            else:
                                lines.append("        raise NotImplementedError")
                        elif cls_name == "ListParameterType":
                            if item.name in ("actual_type", "wire_type"):
                                lines.append("        return list")
                            elif item.name == "convert":
                                lines.append(
                                    "        return [self.item_type.convert(v) for v in wire_value]"
                                )
                            else:
                                lines.append("        raise NotImplementedError")
                        elif cls_name == "MappingParameterType":
                            if item.name in ("actual_type", "wire_type"):
                                lines.append("        return dict")
                            elif item.name == "convert":
                                lines.append(
                                    "        return {self.key_type.convert(k): self.value_type.convert(v) for k, v in wire_value.items()}"
                                )
                            else:
                                lines.append("        raise NotImplementedError")
                        elif item.name == "__init__":
                            lines.append("        pass")
                        else:
                            lines.append("        raise NotImplementedError")
                        lines.append("")
                lines.append("")
                lines.append("")
            elif not is_impl and is_proto:
                if "Protocol" not in base_strs:
                    base_strs.append("Protocol")
                    bases_formatted = f"({', '.join(base_strs)})"
                lines.append(
                    f"class {cls_name}{type_params_formatted}{bases_formatted}:"
                )
                for item in node.body:
                    if isinstance(item, (ast.Assign, ast.AnnAssign)):
                        lines.append(f"    {ast.unparse(item)}")
                methods = [
                    item
                    for item in node.body
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                ]
                has_members = any(
                    isinstance(item, (ast.Assign, ast.AnnAssign)) for item in node.body
                )
                if not methods and not has_members:
                    lines.append(f"    # TODO_{cls_name}_body")
                    lines.append("    pass")
                else:
                    for item in methods:
                        is_prop = any(
                            isinstance(d, ast.Name) and d.id == "property"
                            for d in item.decorator_list
                        )
                        if is_prop:
                            lines.append("    @property")
                        args_str = ast.unparse(item.args)
                        ret_str = (
                            f" -> {ast.unparse(item.returns)}" if item.returns else ""
                        )
                        lines.append(f"    def {item.name}({args_str}){ret_str}:")
                        lines.append(f"        # TODO_{item.name}_body")
                        lines.append("        ...")
                        lines.append("")
                lines.append("")
            elif is_impl and not is_enum and not is_exc:
                if is_cls_singleton:
                    lines.append("@singleton")
                lines.append(
                    f"class {cls_name}{type_params_formatted}{bases_formatted}:"
                )
                lines.append(f"    tier = {tier_val}")
                for item in node.body:
                    if isinstance(item, ast.AnnAssign):
                        lines.append(f"    {ast.unparse(item)}")
                lines.append("")
                has_custom_init = any(
                    isinstance(item, ast.FunctionDef) and item.name == "__init__"
                    for item in node.body
                )
                if not has_custom_init:
                    lines.append("    def __init__(self) -> None:")
                    lines.append("        # TODO___init___body")
                    lines.append("        pass")
                    lines.append("")
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        is_prop = any(
                            isinstance(d, ast.Name) and d.id == "property"
                            for d in item.decorator_list
                        )
                        if is_prop:
                            lines.append("    @property")
                        args_str = ast.unparse(item.args)
                        ret_str = (
                            f" -> {ast.unparse(item.returns)}" if item.returns else ""
                        )
                        lines.append(f"    def {item.name}({args_str}){ret_str}:")
                        lines.append(f"        # TODO_{item.name}_body")
                        if item.name == "__init__":
                            lines.append("        pass")
                        else:
                            lines.append("        raise NotImplementedError")
                        lines.append("")
                lines.append("")
            elif any(ast.unparse(b).startswith("ChildTierOf") for b in node.bases):
                lines.append(f"{stem}: LifecycleTier = system.create_child('{stem}')")
                lines.append(f"{cls_name} = LifecycleTier")
                lines.append("")
                lines.append("")
            else:
                lines.append(
                    f"class {cls_name}{type_params_formatted}{bases_formatted}:"
                )
                for item in node.body:
                    if isinstance(item, (ast.Assign, ast.AnnAssign)):
                        lines.append(f"    {ast.unparse(item)}")
                methods = [
                    item
                    for item in node.body
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                ]
                has_members = any(
                    isinstance(item, (ast.Assign, ast.AnnAssign)) for item in node.body
                )
                if not methods and not has_members:
                    lines.append(f"    # TODO_{cls_name}_body")
                    lines.append("    pass")
                else:
                    for item in methods:
                        is_prop = any(
                            isinstance(d, ast.Name) and d.id == "property"
                            for d in item.decorator_list
                        )
                        if is_prop:
                            lines.append("    @property")
                        args_str = ast.unparse(item.args)
                        ret_str = (
                            f" -> {ast.unparse(item.returns)}" if item.returns else ""
                        )
                        lines.append(f"    def {item.name}({args_str}){ret_str}:")
                        lines.append(f"        # TODO_{item.name}_body")
                        lines.append("        raise NotImplementedError")
                        lines.append("")
                lines.append("")
                lines.append("")



    return "\n".join(lines).strip() + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Maintain a pyright_library BUILD entry.")
    ap.add_argument(
        "build_path_or_module",
        help="path to the package's BUILD.bazel file or module.py",
    )
    ap.add_argument(
        "module_path",
        nargs="?",
        default=None,
        help="path to the module the entry is for",
    )
    ap.add_argument(
        "--deps",
        default="",
        help="comma-separated expected pyright_deps module names (spec-derived)",
    )
    ap.add_argument(
        "--pyi-deps",
        default="",
        help="comma-separated paths to dependent .pyi specification files",
    )
    ap.add_argument(
        "--pyi",
        default="",
        help="path to the module's grounding .pyi specification file",
    )
    ap.add_argument(
        "--scaffold",
        action="store_true",
        help="generate skeleton / assembly code for missing or uninitialized module and exit",
    )
    args = ap.parse_args()

    if args.module_path is not None:
        args.build_path = args.build_path_or_module
    elif args.build_path_or_module.endswith(".py"):
        args.module_path = args.build_path_or_module
        args.build_path = None
    else:
        args.module_path = None
        args.build_path = args.build_path_or_module

    if args.module_path is None:
        return 0

    package = package_of(args.build_path) if args.build_path else ""

    stem = module_stem(args.module_path)
    if stem.endswith("_ext"):
        sys.stderr.write(
            f"{args.module_path}: error: external components (_ext) must not have Python library implementations\n"
        )
        return 1
    srcs = module_file(args.module_path)
    raw_deps = [d for d in args.deps.split(",") if d]
    pyi_paths = [p for p in args.pyi_deps.split(",") if p]
    dir_name = os.path.dirname(args.module_path) or package or "."

    spec_file = find_spec_pyi(
        args.module_path,
        pyi_path=args.pyi or None,
        pyi_deps=pyi_paths,
        build_path=args.build_path,
    )
    if spec_file and not args.pyi:
        args.pyi = spec_file

    if args.scaffold:
        if stem.endswith("_asm"):
            asm_spec = args.pyi or spec_file
            if not asm_spec and not raw_deps:
                sys.stderr.write(
                    f"Cannot scaffold {args.module_path}: specification .pyi not found\n"
                )
                return 1
            if dir_name:
                os.makedirs(dir_name, exist_ok=True)
            asm_content = generate_asm_content(dir_name, raw_deps, spec_file=asm_spec)
            write_text(args.module_path, asm_content)
            return 0
        elif spec_file:
            skeleton = generate_lib_skeleton(spec_file, stem)
            if dir_name:
                os.makedirs(dir_name, exist_ok=True)
            write_text(args.module_path, skeleton)
            return 0
        else:
            sys.stderr.write(
                f"Cannot scaffold {args.module_path}: specification .pyi not found\n"
            )
            return 1

    if args.build_path is None:
        if not os.path.isfile(args.module_path):
            sys.stderr.write(f"File not found: {args.module_path}\n")
            return 1
        mod_content = read_text(args.module_path)
        if spec_file and is_uninitialized_module(mod_content):
            sys.stderr.write(
                f"{args.module_path} is uninitialized (missing implementation classes and functions). Consult your Companion Guide (guides/low_to_lib.md) for required structure.\n"
            )
            return 1
    elif os.path.isfile(args.module_path):
        mod_content = read_text(args.module_path)
        if spec_file and is_uninitialized_module(mod_content):
            sys.stderr.write(
                f"{args.module_path} is uninitialized (missing implementation classes and functions). Consult your Companion Guide (guides/low_to_lib.md) for required structure.\n"
            )
            return 1

    if args.build_path is None:
        sibling_stems = (
            {
                f[:-3]
                for f in os.listdir(dir_name)
                if f.endswith(".py") and f != f"{stem}.py" and f != "__init__.py"
            }
            if os.path.isdir(dir_name)
            else set()
        )

        allowed_deps = compute_allowed_spec_deps(
            spec_file,
            stem,
            is_test=False,
            sibling_stems=None,
            extra_pyi_paths=pyi_paths,
            raw_deps=raw_deps,
        )

        has_declared_deps = bool(raw_deps or args.pyi or pyi_paths or allowed_deps)
        if os.path.exists(args.module_path):
            pre_singleton_errors = check_singleton_registration(args.module_path)
            if pre_singleton_errors:
                for err in pre_singleton_errors:
                    sys.stderr.write(err + "\n")
                return 1

        if (
            has_declared_deps
            and os.path.exists(args.module_path)
            and not stem.endswith("_asm")
        ):
            strip_do_not_edit_markers(args.module_path)
        if os.path.exists(args.module_path) and not stem.endswith("_asm"):
            maintain_impl_lifecycle(args.module_path, spec_file=args.pyi or spec_file)

        syntax_errors = check_syntax(args.module_path)
        if syntax_errors:
            for err in syntax_errors:
                sys.stderr.write(err + "\n")
            return 1

        structure_errors = check_lib_structure(args.module_path)
        asm_errors = check_asm_structure(
            args.module_path, spec_file=args.pyi or spec_file
        )
        import_errors = check_sibling_imports(dir_name, args.module_path)
        impl_errors = check_impl_imports(args.module_path)
        singleton_errors = check_singleton_registration(args.module_path)
        exception_errors = check_exception_eating(args.module_path)
        framework_errors = check_framework_imports(args.module_path)
        dataclass_errors = check_dataclass_stubs(args.module_path)
        frozen_exception_errors = check_no_frozen_exceptions(args.module_path)
        stub_errors = check_no_stubs(args.module_path)
        type_ignore_errors = check_type_ignore(args.module_path)
        pragma_errors = check_no_pragma_no_cover(args.module_path)
        broad_pragma_errors = check_no_broad_exception_pragma(args.module_path)
        type_errors = check_public_types(
            args.module_path,
            pyi_path=spec_file,
            pyi_deps=pyi_paths,
            build_path=None,
        )
        func_errors = check_public_functions(
            args.module_path,
            pyi_path=spec_file,
            pyi_deps=pyi_paths,
            build_path=None,
        )
        sig_errors = check_signature_alignment(
            args.module_path,
            pyi_path=spec_file,
            pyi_deps=pyi_paths,
            build_path=None,
        )
        dead_code_errors = check_dead_code(args.module_path)
        cross_part_errors = check_cross_part_imports(dir_name, args.module_path)
        undeclared_errors = (
            check_undeclared_imports(args.module_path, sorted(allowed_deps))
            if has_declared_deps
            else []
        )
        all_errors = (
            structure_errors
            + asm_errors
            + import_errors
            + cross_part_errors
            + impl_errors
            + singleton_errors
            + exception_errors
            + framework_errors
            + dataclass_errors
            + frozen_exception_errors
            + stub_errors
            + type_ignore_errors
            + pragma_errors
            + broad_pragma_errors
            + type_errors
            + func_errors
            + sig_errors
            + dead_code_errors
            + check_no_relative_parent_imports(args.module_path)
            + undeclared_errors
        )

        if all_errors:
            for err in all_errors:
                sys.stderr.write(err + "\n")
            return 1
        return 0

    pkg_build_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(args.build_path))),
        "BUILD.bazel",
    )
    pkg_deps = None
    if os.path.isfile(pkg_build_path):
        pkg_deps = parse_package_build_dependencies(
            pkg_build_path, stem, resolve_cross_package=False
        )

    if pkg_deps is not None:
        derived_info = compute_lib_derived_info(
            parent_build_file=pkg_build_path,
            stem=stem,
            package=package,
            mod_path=args.module_path,
            pyi_path=args.pyi,
        )
        if derived_info is None:
            lib_deps = []
            allowed_deps = {stem}
            target_deps = []
            uses_lifecycle = False
        else:
            lib_deps = derived_info.expected_deps
            allowed_deps = derived_info.allowed_deps
            target_deps = derived_info.target_deps
            uses_lifecycle = derived_info.uses_lifecycle

        has_declared_deps = True
        import_map, label_map, sibling_stems = build_module_resolution_map(
            args.build_path, dir_name, raw_deps
        )
        if os.path.exists(args.module_path) and not stem.endswith("_asm"):
            rewrite_lib_imports(args.module_path, dir_name, import_map, sibling_stems)
            strip_do_not_edit_markers(args.module_path)
            maintain_impl_lifecycle(args.module_path, spec_file=args.pyi or spec_file)

        syntax_errors = check_syntax(args.module_path)
        if syntax_errors:
            for err in syntax_errors:
                sys.stderr.write(err + "\n")
            return 1

        has_pip_req = any(d.startswith("requirement(") for d in target_deps)
        if not os.path.exists(args.build_path):
            d = os.path.dirname(args.build_path)
            if d:
                os.makedirs(d, exist_ok=True)
            header = (
                "# " + (package + "/BUILD.bazel" if package else "BUILD.bazel") + "\n"
            )
            loads = load_line(["pyright_library"])
            if has_pip_req:
                loads += '\nload("@pip//:requirements.bzl", "requirement")'
            write_text(args.build_path, header + loads + "\n")
        orig_text = read_text(args.build_path)
        text = orig_text
        text = ensure_load(text, ["pyright_library"])
        if has_pip_req:
            text = ensure_pip_load(text)

        text = ensure_target(
            text,
            RULE,
            stem,
            srcs,
            lib_deps,
            package,
            target_deps=target_deps,
            exact_deps=True,
        )
        if text != orig_text:
            try:
                write_text(args.build_path, text)
            except (PermissionError, OSError) as e:
                actual_targets = parse_targets_by_rule(args.build_path, RULE)
                actual_deps = actual_targets.get(stem)
                if actual_deps is not None:
                    missing = set(lib_deps) - set(actual_deps)
                    if not missing:
                        pass
                    else:
                        sys.stderr.write(
                            f"Cannot update read-only BUILD file: {args.build_path} (missing deps: {sorted(missing)})\n"
                        )
                        return 1
                else:
                    sys.stderr.write(
                        f"Cannot update read-only BUILD file: {args.build_path} ({e})\n"
                    )
                    return 1
    else:
        allowed_deps = set()
        for d in raw_deps:
            m = re.search(r'requirement\(["\']([^"\']+)["\']\)', d)
            if m:
                allowed_deps.add(m.group(1))
            elif ":" in d:
                allowed_deps.add(d.split(":")[-1])
            elif d and not d.startswith("//"):
                allowed_deps.add(d)

        if args.pyi:
            for d in parse_pyi_dependencies(args.pyi, pyi_paths):
                allowed_deps.add(d)
        elif pyi_paths:
            for d in parse_pyi_dependencies("", pyi_paths):
                allowed_deps.add(d)

        for d in extract_target_pyright_deps(args.build_path, RULE, stem):
            allowed_deps.add(d.split(":")[-1])
        allowed_deps = {d for d in allowed_deps if not d.endswith("_ext")}

        if not allowed_deps and os.path.exists(args.module_path):
            parsed = parse_dependency_header(read_text(args.module_path))
            if parsed is not None:
                allowed_deps = set(parsed)

        import_map, label_map, sibling_stems = build_module_resolution_map(
            args.build_path, dir_name, raw_deps
        )
        if os.path.exists(args.module_path) and not stem.endswith("_asm"):
            _, imported_cross_parts = rewrite_lib_imports(
                args.module_path, dir_name, import_map, sibling_stems
            )
            for s in imported_cross_parts:
                if s in label_map and label_map[s] not in raw_deps:
                    raw_deps.append(label_map[s])
                allowed_deps.add(s)

        has_declared_deps = bool(raw_deps or args.pyi or pyi_paths or allowed_deps)
        if os.path.exists(args.module_path):
            pre_singleton_errors = check_singleton_registration(args.module_path)
            if pre_singleton_errors:
                for err in pre_singleton_errors:
                    sys.stderr.write(err + "\n")
                return 1

        if (
            has_declared_deps
            and os.path.exists(args.module_path)
            and not stem.endswith("_asm")
        ):
            strip_do_not_edit_markers(args.module_path)
        if os.path.exists(args.module_path) and not stem.endswith("_asm"):
            maintain_impl_lifecycle(args.module_path, spec_file=args.pyi or spec_file)

        syntax_errors = check_syntax(args.module_path)
        if syntax_errors:
            for err in syntax_errors:
                sys.stderr.write(err + "\n")
            return 1

        # Separate library dependencies from external specification dependencies
        lib_deps = []
        for d in raw_deps:
            stem_d = d.split(":")[-1]
            if stem_d.endswith("_ext"):
                candidates = [
                    p
                    for p in pyi_paths
                    if os.path.splitext(os.path.basename(p))[0] == stem_d
                ]
                if not candidates:
                    ext_spec_name = f"{stem_d}.pyi"
                    build_dir = os.path.dirname(args.build_path)
                    for search_dir in [
                        os.path.join(build_dir, "..", "grounding"),
                        os.path.join(build_dir, "..", "specs", "grounding"),
                        os.path.join(build_dir, "..", "low"),
                        "specs/grounding",
                    ]:
                        candidate = os.path.join(search_dir, ext_spec_name)
                        if os.path.isfile(candidate):
                            pyi_paths.append(candidate)
                            break
                    if not any(
                        os.path.splitext(os.path.basename(p))[0] == stem_d
                        for p in pyi_paths
                    ):
                        curr_b = os.path.abspath(build_dir)
                        while curr_b and curr_b != os.path.dirname(curr_b):
                            if os.path.basename(curr_b) == "parts":
                                for cand in Path(curr_b).glob(
                                    f"*/grounding/{ext_spec_name}"
                                ):
                                    pyi_paths.append(str(cand))
                                    break
                                for cand in Path(curr_b).glob(f"*/low/{ext_spec_name}"):
                                    pyi_paths.append(str(cand))
                                    break
                                break
                            curr_b = os.path.dirname(curr_b)
            else:
                lib_deps.append(d)

        target_deps = []
        for p in pyi_paths:
            for dep_expr in parse_spec_build_dependencies(p):
                if dep_expr not in target_deps:
                    target_deps.append(dep_expr)

        has_pip_req = any(d.startswith("requirement(") for d in target_deps)

        if not os.path.exists(args.build_path):
            d = os.path.dirname(args.build_path)
            if d:
                os.makedirs(d, exist_ok=True)
            header = (
                "# " + (package + "/BUILD.bazel" if package else "BUILD.bazel") + "\n"
            )
            loads = load_line(["pyright_library"])
            if has_pip_req:
                loads += '\nload("@pip//:requirements.bzl", "requirement")'
            write_text(args.build_path, header + loads + "\n")
        orig_text = read_text(args.build_path)
        text = orig_text
        text = ensure_load(text, ["pyright_library"])
        if has_pip_req:
            text = ensure_pip_load(text)
        roots = sorted(set(lib_deps + local_imports(package, args.module_path)))
        deps = transitive_closure(package, roots)
        text = ensure_target(
            text, RULE, stem, srcs, deps, package, target_deps=target_deps
        )
        if text != orig_text:
            try:
                write_text(args.build_path, text)
            except (PermissionError, OSError) as e:
                actual_targets = parse_targets_by_rule(args.build_path, RULE)
                actual_deps = actual_targets.get(stem)
                if actual_deps is not None:
                    expected_labels = set()
                    for d in deps:
                        if d.startswith("//"):
                            expected_labels.add(d)
                        elif d.startswith(":"):
                            expected_labels.add(d)
                        else:
                            expected_labels.add(f":{d}")
                    missing = expected_labels - set(actual_deps)
                    if not missing:
                        pass
                    else:
                        sys.stderr.write(
                            f"Cannot update read-only BUILD file: {args.build_path} (missing deps: {sorted(missing)})\n"
                        )
                        return 1
                else:
                    sys.stderr.write(
                        f"Cannot update read-only BUILD file: {args.build_path} ({e})\n"
                    )
                    return 1

    structure_errors = check_lib_structure(args.module_path)
    asm_errors = check_asm_structure(args.module_path, spec_file=args.pyi or spec_file)
    import_errors = check_sibling_imports(package, args.module_path)
    cross_part_errors = check_cross_part_imports(package, args.module_path)
    impl_errors = check_impl_imports(args.module_path)
    singleton_errors = check_singleton_registration(args.module_path)
    exception_errors = check_exception_eating(args.module_path)
    framework_errors = check_framework_imports(args.module_path)
    dataclass_errors = check_dataclass_stubs(args.module_path)
    frozen_exception_errors = check_no_frozen_exceptions(args.module_path)
    stub_errors = check_no_stubs(args.module_path)
    type_ignore_errors = check_type_ignore(args.module_path)
    pragma_errors = check_no_pragma_no_cover(args.module_path)
    broad_pragma_errors = check_no_broad_exception_pragma(args.module_path)
    type_errors = check_public_types(
        args.module_path,
        pyi_path=args.pyi or None,
        pyi_deps=pyi_paths,
        build_path=args.build_path,
    )
    func_errors = check_public_functions(
        args.module_path,
        pyi_path=args.pyi or None,
        pyi_deps=pyi_paths,
        build_path=args.build_path,
    )
    sig_errors = check_signature_alignment(
        args.module_path,
        pyi_path=args.pyi or None,
        pyi_deps=pyi_paths,
        build_path=args.build_path,
    )
    dead_code_errors = check_dead_code(args.module_path)
    undeclared_errors = (
        check_undeclared_imports(args.module_path, sorted(allowed_deps))
        if has_declared_deps
        else []
    )
    all_errors = (
        structure_errors
        + asm_errors
        + import_errors
        + cross_part_errors
        + impl_errors
        + singleton_errors
        + exception_errors
        + framework_errors
        + dataclass_errors
        + frozen_exception_errors
        + stub_errors
        + type_ignore_errors
        + pragma_errors
        + broad_pragma_errors
        + type_errors
        + func_errors
        + sig_errors
        + dead_code_errors
        + check_no_relative_parent_imports(args.module_path)
        + undeclared_errors
    )

    if all_errors:
        for err in all_errors:
            sys.stderr.write(err + "\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
