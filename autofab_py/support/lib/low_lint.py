#!/usr/bin/env python3
"""
low_lint.py — structural and contract linter for Low-Level Specifications (low/*.pyi).

Usage:
    python3 autofab_py/support/lib/low_lint.py [files...]
    python3 autofab_py/support/lib/low_lint.py [--deps dep1 dep2 ...] -- [target files...]

Checks:
  1. File type handling:
     - External specs (*_ext.pyi): Strictly a module docstring with required markdown sections, no Python AST statements.
     - Assembly specs (*_asm.pyi): Strictly imports, optional module docstring, and `def __initialize__() -> None:` with `CONSTITUENTS:`.
     - Standard specs (*.pyi, *_impl.pyi): Pure structural stubs without executable statements.
  2. Free-floating `#` comments outside docstrings are prohibited.
  3. Classes must be decorated with ontological markers: `@singleton_type`, `@poly_type`, `@data_type`, `@variant`, or `@dataclass`.
  4. Service classes (@singleton_type, @poly_type) members must be decorated with either `@property` or `@operation` (and optionally `@override`).
  5. Property methods must take strictly `self`; operation methods must take `self` as the first parameter.
  6. Method parameters and return types must declare explicit type annotations; bodies must be strictly `...`.
  7. Docstrings are closed strictly to allowed sections (`Args:`, `Returns:`, `CONSTITUENTS:`, `INVARIANTS:`, `PRECONDITIONS:`, `POSTCONDITIONS:`).
  8. Prohibited legacy sections (`REQUIREMENTS:`, `ASSUMPTIONS:`, `NEW_PREDICATES:`, `RULES:`, `GROUNDING_*`) are rejected.
  9. Contract entries under `CONSTITUENTS:`, `INVARIANTS:`, `PRECONDITIONS:`, `POSTCONDITIONS:` must start with `- `.
 10. Contract sentences under `INVARIANTS:`, `PRECONDITIONS:`, and `POSTCONDITIONS:` must end with a period (`.`).
 11. Class invariants must not be repeated as operation preconditions in the same class.
 12. In implementation specifications (*_impl.pyi), top-level imports declare all modules specified in front-matter 'imports:' of the high-level specification (high/<name>_impl.md), and every imported module must be utilized in AST signatures or cited in at least one GROUNDING: section.
 13. In non-external specifications (*.pyi, *_impl.pyi), host markers and shared configuration filenames must be grounded via imported external boundary 'autofab_files_ext'.
"""

from __future__ import annotations

import ast
import os
import re
import sys
import tomllib
from pathlib import Path

try:
    from support.lib import app_info
except Exception:
    try:
        from autofab_py.support.lib import app_info
    except Exception:
        import app_info  # type: ignore

ROOT = Path(__file__).resolve().parent.parent.parent.parent
MY_METHODOLOGY = f"//{Path(__file__).resolve().parent.parent.parent.name}"


def find_all_parts_dirs() -> list[Path]:
    dirs: list[Path] = []
    if not ROOT.exists():
        return dirs
    for entry in sorted(ROOT.iterdir()):
        if entry.is_dir() and not entry.name.startswith("."):
            p = entry / "parts"
            if p.is_dir():
                for cf in app_info.get_config_filenames():
                    cfg = p / cf
                    if cfg.is_file():
                        try:
                            with open(cfg, "rb") as f:
                                data = tomllib.load(f)
                            if data.get("methodology") == MY_METHODOLOGY:
                                dirs.append(p)
                                break
                        except Exception:
                            pass
    return dirs


ALLOWED_DOCSTRING_SECTIONS = {
    "Args:",
    "Returns:",
    "CONSTITUENTS:",
    "INVARIANTS:",
    "PRECONDITIONS:",
    "POSTCONDITIONS:",
    "GROUNDING:",
    "Raises:",
    "Yields:",
}

PROHIBITED_DOCSTRING_SECTIONS = {
    "REQUIREMENTS:",
    "ASSUMPTIONS:",
    "NEW_PREDICATES:",
    "RULES:",
    "GROUNDING_PROVISIONS:",
    "GROUNDING_REQUIREMENTS:",
    "GROUNDING_ASSUMPTIONS:",
    "GROUNDING_IMPLEMENTS:",
}

CLASS_DECORATORS = {
    "singleton_type",
    "poly_type",
    "data_type",
    "variant",
    "dataclass",
}


def _check_comments(content: str, fname: str) -> list[str]:
    """Ensures no free-floating # comments outside docstrings."""
    errors: list[str] = []
    in_triple = False
    triple_delim = ""
    in_metadata = False

    for line_no, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if stripped in ("# --- CLEANROOM METADATA ---", "# --- AUTOFAB METADATA ---"):
            in_metadata = True
            continue
        if in_metadata:
            if stripped in (
                "# --- END CLEANROOM METADATA ---",
                "# --- END AUTOFAB METADATA ---",
            ):
                in_metadata = False
            continue
        # Track triple-quote boundary
        idx = 0
        while idx < len(stripped):
            if not in_triple:
                if stripped[idx : idx + 3] in ('"""', "'''"):
                    in_triple = True
                    triple_delim = stripped[idx : idx + 3]
                    idx += 3
                    continue
                elif stripped[idx] == "#":
                    errors.append(
                        f"{fname}:{line_no}: error: free-floating '#' comment prohibited in low-level specifications: '{stripped}'"
                    )
                    break
            else:
                if stripped[idx : idx + 3] == triple_delim:
                    in_triple = False
                    triple_delim = ""
                    idx += 3
                    continue
            idx += 1

    return errors


def _is_enum_class(node: ast.ClassDef) -> bool:
    """Checks whether a class inherits from Enum."""
    for base in node.bases:
        if isinstance(base, ast.Name) and base.id == "Enum":
            return True
        if isinstance(base, ast.Attribute) and base.attr == "Enum":
            return True
    return False


def _check_docstring_contracts(
    doc: str, fname: str, node_name: str, node_lineno: int, is_impl: bool = False
) -> tuple[list[str], set[str], set[str]]:
    """Validates docstring section structure, bullet format, and period terminations.

    Returns (errors, invariants_set, preconditions_set).
    """
    errors: list[str] = []
    invariants: set[str] = set()
    preconditions: set[str] = set()

    lines = doc.splitlines()
    cur_section: str | None = None
    cur_bullet: str | None = None
    cur_bullet_lineno: int = 0

    def finish_bullet():
        nonlocal cur_bullet, cur_bullet_lineno
        if cur_bullet is not None:
            if cur_section in (
                "INVARIANTS:",
                "PRECONDITIONS:",
                "POSTCONDITIONS:",
                "GROUNDING:",
            ):
                if not cur_bullet.endswith("."):
                    errors.append(
                        f"{fname}:{cur_bullet_lineno}: error: sentence under '{cur_section}' must end with a period: '{cur_bullet}'"
                    )
            if cur_section == "INVARIANTS:":
                invariants.add(cur_bullet)
            elif cur_section == "PRECONDITIONS:":
                preconditions.add(cur_bullet)
            cur_bullet = None

    for offset, raw_line in enumerate(lines):
        line = raw_line.strip()
        line_num = node_lineno + offset

        if not line:
            finish_bullet()
            continue

        # Detect potential section headers
        if line in PROHIBITED_DOCSTRING_SECTIONS:
            finish_bullet()
            errors.append(
                f"{fname}:{line_num}: error: prohibited docstring section '{line}' in '{node_name}'"
            )
            cur_section = None
            continue

        if (line.endswith(":") and re.match(r"^[A-Z_]+:$", line)) or line in (
            "Args:",
            "Returns:",
            "Raises:",
            "Yields:",
        ):
            finish_bullet()
            if line in ALLOWED_DOCSTRING_SECTIONS:
                if line == "GROUNDING:" and not is_impl:
                    errors.append(
                        f"{fname}:{line_num}: error: 'GROUNDING:' section only permitted in implementation specifications (*_impl.pyi) in '{node_name}'"
                    )
                    cur_section = None
                else:
                    cur_section = line
            else:
                errors.append(
                    f"{fname}:{line_num}: error: unknown docstring section '{line}' in '{node_name}'"
                )
                cur_section = None
            continue

        if cur_section in (
            "INVARIANTS:",
            "PRECONDITIONS:",
            "POSTCONDITIONS:",
            "CONSTITUENTS:",
            "GROUNDING:",
        ):
            if line.startswith("- "):
                finish_bullet()
                cur_bullet = line[2:].strip()
                cur_bullet_lineno = line_num
            elif cur_bullet is not None and (
                raw_line.startswith("  ")
                or raw_line.startswith("\t")
                or raw_line.startswith("    ")
            ):
                cur_bullet += " " + line
            else:
                finish_bullet()
                errors.append(
                    f"{fname}:{line_num}: error: entry under '{cur_section}' must start with '- ': '{line}'"
                )

    finish_bullet()
    return errors, invariants, preconditions


_PRIVATE_FIELD_RE = re.compile(r"(?<![a-zA-Z0-9_])_[a-z][a-z0-9_]*\b")
_PROCEDURAL_PHRASE_RE = re.compile(
    r"\b(iterates through|loops over|pops from|decision stack|shallow copy)\b",
    re.IGNORECASE,
)


def _check_declarative_grounding(
    doc: str,
    fname: str,
    node_name: str,
    node_lineno: int,
) -> list[str]:
    """Flags private field leakage and procedural loop narration in GROUNDING: sections."""
    findings: list[str] = []
    in_grounding = False
    for offset, raw_line in enumerate(doc.splitlines()):
        stripped = raw_line.strip()
        if stripped == "GROUNDING:":
            in_grounding = True
            continue
        if (stripped.endswith(":") and re.match(r"^[A-Z_]+:$", stripped)) or stripped in (
            "Args:",
            "Returns:",
            "Raises:",
            "Yields:",
        ):
            in_grounding = False
            continue
        if not in_grounding or not stripped:
            continue
        line_num = node_lineno + offset
        for match in _PRIVATE_FIELD_RE.finditer(stripped):
            ident = match.group(0)
            if ident.startswith("__") or ident in ("_impl", "_ext", "_asm"):
                continue
            findings.append(
                f"{fname}:{line_num}: procedural leakage in GROUNDING: of '{node_name}' prescribes private identifier '{ident}'"
            )
        proc_match = _PROCEDURAL_PHRASE_RE.search(stripped)
        if proc_match:
            findings.append(
                f"{fname}:{line_num}: procedural leakage in GROUNDING: of '{node_name}' uses imperative/incidental phrase '{proc_match.group(0)}'"
            )
    return findings


def _check_ext_snippets(doc: str, fname: str) -> list[str]:
    """Flags complete algorithmic implementations inside *_ext.pyi Usage Snippets."""
    findings: list[str] = []
    for match in re.finditer(r"```python\s*\n(.*?)```", doc, re.DOTALL):
        snippet = match.group(1)
        try:
            snippet_tree = ast.parse(snippet)
        except SyntaxError:
            continue
        for node in ast.walk(snippet_tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                nested_funcs = [
                    child
                    for child in ast.walk(node)
                    if child is not node
                    and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                ]
                stmt_count = sum(
                    1
                    for child in ast.walk(node)
                    if isinstance(child, ast.stmt) and child is not node
                )
                if nested_funcs or stmt_count > 25:
                    findings.append(
                        f"{fname}:1: procedural code-dump in Usage Snippets: function '{node.name}' ({stmt_count} statements) belongs in library code, not *_ext.pyi"
                    )
    return findings


def lint_low_file(
    file_path: Path,
    *,
    strict_declarative: bool = False,
    warnings_out: list[str] | None = None,
) -> list[str]:
    fname = file_path.name
    stem = file_path.stem
    is_ext = stem.endswith("_ext")
    is_asm = stem.endswith("_asm")
    is_impl = stem.endswith("_impl")

    errors: list[str] = []

    try:
        content = file_path.read_text(encoding="utf-8")
    except OSError as e:
        return [f"{fname}:1: error: cannot read file: {e}"]

    if not content.strip():
        return [f"{fname}:1: error: empty low-level specification file"]

    # Validate specification contract slugs (syntax and local file uniqueness)
    try:
        from . import slug_lint
    except ImportError:
        import slug_lint  # type: ignore
    errors.extend(slug_lint.validate_spec_slugs(content, str(file_path)))

    # 1. Comment checks (no free-floating # comments)
    errors.extend(_check_comments(content, fname))

    # 2. AST parsing
    try:
        tree = ast.parse(content, filename=str(file_path))
    except SyntaxError as e:
        return [f"{fname}:{e.lineno or 1}: error: syntax error: {e.msg}"]

    # 3. External Specification handling (*_ext.pyi)
    if is_ext:
        non_doc_stmts = [
            s
            for s in tree.body
            if not (
                isinstance(s, ast.Expr)
                and isinstance(s.value, ast.Constant)
                and isinstance(s.value.value, str)
            )
        ]
        if non_doc_stmts:
            first_non_doc = non_doc_stmts[0]
            errors.append(
                f"{fname}:{first_non_doc.lineno}: error: external specification stubs (_ext.pyi) must contain strictly a module docstring without Python AST code"
            )
        doc = ast.get_docstring(tree) or ""
        required_ext_sections = [
            "## External Mechanics & API Documentation",
            "## Build Dependencies",
            "## Usage Snippets",
        ]
        for sec in required_ext_sections:
            if sec not in doc:
                errors.append(
                    f"{fname}:1: error: external specification missing required section '{sec}'"
                )
        for msg in _check_ext_snippets(doc, fname):
            if strict_declarative:
                errors.append(msg.replace(": procedural ", ": error: procedural ", 1))
            elif warnings_out is not None:
                warnings_out.append(msg.replace(": procedural ", ": warning: procedural ", 1))
        return errors

    # 4. Assembly Specification handling (*_asm.pyi)
    if is_asm:
        has_init = False
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            if (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                continue
            if isinstance(node, ast.FunctionDef) and node.name == "__initialize__":
                has_init = True
                if node.decorator_list:
                    errors.append(
                        f"{fname}:{node.lineno}: error: assembly '__initialize__()' must have no decorators"
                    )
                if node.args.args:
                    errors.append(
                        f"{fname}:{node.lineno}: error: assembly '__initialize__()' must take no parameters"
                    )
                if node.returns is None or ast.unparse(node.returns) != "None":
                    errors.append(
                        f"{fname}:{node.lineno}: error: assembly '__initialize__()' return type annotation must be 'None'"
                    )
                doc = ast.get_docstring(node)
                if not doc or "CONSTITUENTS:" not in doc:
                    errors.append(
                        f"{fname}:{node.lineno}: error: assembly '__initialize__()' docstring must contain 'CONSTITUENTS:' section"
                    )
                else:
                    d_errs, _, _ = _check_docstring_contracts(
                        doc, fname, "__initialize__", node.lineno
                    )
                    errors.extend(d_errs)
                # Check body is strictly ...
                body_stmts = [
                    s
                    for s in node.body
                    if not (
                        isinstance(s, ast.Expr)
                        and isinstance(s.value, ast.Constant)
                        and isinstance(s.value.value, str)
                    )
                ]
                if not (
                    len(body_stmts) == 1
                    and isinstance(body_stmts[0], ast.Expr)
                    and isinstance(body_stmts[0].value, ast.Constant)
                    and body_stmts[0].value.value is ...
                ):
                    errors.append(
                        f"{fname}:{node.lineno}: error: assembly '__initialize__()' body must be strictly '...'"
                    )
            else:
                errors.append(
                    f"{fname}:{node.lineno}: error: assembly specification may only declare imports and 'def __initialize__() -> None:'"
                )

        if not has_init:
            errors.append(
                f"{fname}:1: error: assembly specification missing 'def __initialize__() -> None:'"
            )
        return errors

    # 5. Standard Specification handling (*.pyi and *_impl.pyi)
    # Validate module docstring if present
    module_doc = ast.get_docstring(tree)
    if module_doc:
        d_errs, _, _ = _check_docstring_contracts(
            module_doc, fname, "module", 1, is_impl=is_impl
        )
        errors.extend(d_errs)
        if is_impl:
            for msg in _check_declarative_grounding(module_doc, fname, "module", 1):
                if strict_declarative:
                    errors.append(msg.replace(": procedural ", ": error: procedural ", 1))
                elif warnings_out is not None:
                    warnings_out.append(msg.replace(": procedural ", ": warning: procedural ", 1))

    # 5a. High-Level Import Parity Audit (*.pyi and *_impl.pyi)
    if not is_asm and not is_ext:
        high_path = file_path.parent.parent / "high" / f"{stem}.md"
        if not high_path.exists():
            parts_cand = (
                file_path.parent.parent.parent
                if file_path.parent.parent.parent.name == "parts"
                else None
            )
            candidates: list[Path] = []
            if parts_cand and parts_cand.is_dir():
                candidates = list(parts_cand.glob(f"*/high/{stem}.md"))
            if not candidates:
                for p in find_all_parts_dirs():
                    candidates.extend(p.glob(f"*/high/{stem}.md"))
                    if candidates:
                        break
            if candidates:
                high_path = candidates[0]

        if high_path.exists():
            tree_imports: set[str] = set()
            for stmt in tree.body:
                if isinstance(stmt, ast.Import):
                    for a in stmt.names:
                        tree_imports.add(a.name)
                        tree_imports.add(a.name.split(".")[-1])
                elif isinstance(stmt, ast.ImportFrom):
                    if stmt.module:
                        tree_imports.add(stmt.module)
                        tree_imports.add(stmt.module.split(".")[-1])
                    for a in stmt.names:
                        tree_imports.add(a.name)
                        tree_imports.add(a.name.split(".")[-1])

            if is_impl:
                try:
                    high_content = high_path.read_text(encoding="utf-8")
                    for h_line in high_content.splitlines():
                        h_stripped = h_line.strip()
                        if h_stripped.startswith("imports:"):
                            h_raw = h_stripped[len("imports:") :].strip()
                            if h_raw:
                                for h_imp in [
                                    i.strip() for i in h_raw.split(",") if i.strip()
                                ]:
                                    if (
                                        not h_imp.endswith("_ext")
                                        and h_imp not in tree_imports
                                    ):
                                        errors.append(
                                            f"{fname}:1: error: implementation stub missing import for '{h_imp}' declared in '{high_path.name}'"
                                        )
                            break
                except OSError:
                    pass

                # Implementation import accountability
                ast_symbols: set[str] = set()
                for node in ast.walk(tree):
                    if isinstance(node, (ast.Import, ast.ImportFrom)):
                        continue
                    if isinstance(node, ast.Name):
                        ast_symbols.add(node.id)
                    elif isinstance(node, ast.Attribute):
                        ast_symbols.add(node.attr)
                        val = node.value
                        while isinstance(val, ast.Attribute):
                            val = val.value
                        if isinstance(val, ast.Name):
                            ast_symbols.add(val.id)
                    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                        ast_symbols.add(node.value)

                grounding_text = ""
                for node in ast.walk(tree):
                    if isinstance(
                        node,
                        (
                            ast.FunctionDef,
                            ast.AsyncFunctionDef,
                            ast.ClassDef,
                            ast.Module,
                        ),
                    ):
                        doc = ast.get_docstring(node)
                        if doc and "GROUNDING:" in doc:
                            in_g = False
                            for line in doc.splitlines():
                                s = line.strip()
                                if s == "GROUNDING:":
                                    in_g = True
                                elif (
                                    s.endswith(":") and re.match(r"^[A-Z_]+:$", s)
                                ) or s in ("Args:", "Returns:", "Raises:", "Yields:"):
                                    in_g = False
                                elif in_g:
                                    grounding_text += " " + s

                def get_exported_classes_for_dep(dep_name: str) -> set[str]:
                    classes: set[str] = set()
                    candidates: list[Path] = []
                    parts_cand = (
                        file_path.parent.parent.parent
                        if file_path.parent.parent.parent.name == "parts"
                        else None
                    )
                    if parts_cand and parts_cand.is_dir():
                        candidates = list(parts_cand.glob(f"*/low/{dep_name}.pyi"))
                        if not candidates:
                            candidates = list(
                                parts_cand.glob(f"*/low/{dep_name}_ext.pyi")
                            )
                    if not candidates:
                        for p in find_all_parts_dirs():
                            candidates.extend(p.glob(f"*/low/{dep_name}.pyi"))
                            if not candidates:
                                candidates.extend(p.glob(f"*/low/{dep_name}_ext.pyi"))
                            if candidates:
                                break
                    for cand in candidates:
                        try:
                            c_tree = ast.parse(cand.read_text(encoding="utf-8"))
                            for s in c_tree.body:
                                if isinstance(s, ast.ClassDef):
                                    classes.add(s.name)
                        except (SyntaxError, OSError):
                            pass
                    return classes

                exempt_modules = {
                    "typing",
                    "framework",
                    "support.lib.lifecycle",
                    "pathlib",
                    "enum",
                    "dataclasses",
                    "os",
                    "sys",
                    "re",
                    "agent_session",
                    "session",
                }

                for stmt in tree.body:
                    if isinstance(stmt, ast.Import):
                        for a in stmt.names:
                            mod = a.name
                            if (
                                mod in exempt_modules
                                or mod.startswith("framework")
                                or mod.startswith("support.")
                            ):
                                continue
                            classes = get_exported_classes_for_dep(mod)
                            in_ast = (mod in ast_symbols) or any(
                                c in ast_symbols for c in classes
                            )
                            in_grounding = bool(
                                re.search(
                                    r"\b" + re.escape(mod) + r"\b", grounding_text
                                )
                            ) or any(
                                bool(
                                    re.search(
                                        r"\b" + re.escape(c) + r"\b", grounding_text
                                    )
                                )
                                for c in classes
                            )
                            if not in_ast and not in_grounding:
                                errors.append(
                                    f"{fname}:{stmt.lineno}: error: imported module '{mod}' is neither utilized in type signatures/inheritance nor cited in any GROUNDING: section"
                                )
            elif not is_asm and not is_ext:
                try:
                    high_content = high_path.read_text(encoding="utf-8")
                    for h_l_num, h_line in enumerate(
                        high_content.splitlines(), start=1
                    ):
                        h_stripped = h_line.strip()
                        if h_stripped.startswith("imports:"):
                            h_raw = h_stripped[len("imports:") :].strip()
                            if h_raw:
                                for h_imp in [
                                    i.strip() for i in h_raw.split(",") if i.strip()
                                ]:
                                    if h_imp not in tree_imports:
                                        errors.append(
                                            f"{high_path.name}:{h_l_num}: error: interface specification imports '{h_imp}', but low-level specification '{fname}' does not use it (unnecessary interface import)"
                                        )
                            break
                except OSError:
                    pass

    if is_impl:
        class_defs = [s for s in tree.body if isinstance(s, ast.ClassDef)]
        if class_defs:
            has_singleton = any(
                any(
                    (
                        d.id
                        if isinstance(d, ast.Name)
                        else (
                            d.func.id
                            if isinstance(d, ast.Call) and isinstance(d.func, ast.Name)
                            else ""
                        )
                    )
                    == "singleton_type"
                    for d in c.decorator_list
                )
                for c in class_defs
            )
            if not has_singleton:
                errors.append(
                    f"{fname}:1: error: implementation specification defining classes must declare at least one '@singleton_type' service; an _impl component with no singletons has nothing to test"
                )

    for stmt in tree.body:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            continue
        if (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, str)
        ):
            continue
        if isinstance(stmt, (ast.Assign, ast.AnnAssign, getattr(ast, "TypeAlias", ()))):
            # Type alias or constant
            continue
        if isinstance(stmt, ast.FunctionDef) and stmt.name == "__orphan__":
            # Top-level orphan contract
            doc = ast.get_docstring(stmt)
            if not doc:
                errors.append(
                    f"{fname}:{stmt.lineno}: error: '__orphan__()' must have a docstring with 'POSTCONDITIONS:'"
                )
            else:
                d_errs, _, _ = _check_docstring_contracts(
                    doc, fname, "__orphan__", stmt.lineno, is_impl=is_impl
                )
                errors.extend(d_errs)
            continue
        if not isinstance(stmt, ast.ClassDef):
            errors.append(
                f"{fname}:{stmt.lineno}: error: unsupported top-level statement: {type(stmt).__name__}"
            )
            continue

        # Class validation
        cls_node = stmt
        is_enum = _is_enum_class(cls_node)
        decs: list[str] = []
        for d in cls_node.decorator_list:
            if isinstance(d, ast.Name):
                decs.append(d.id)
            elif isinstance(d, ast.Call) and isinstance(d.func, ast.Name):
                decs.append(d.func.id)

        recognized_decs = [d for d in decs if d in CLASS_DECORATORS]
        if not recognized_decs and not is_enum:
            errors.append(
                f"{fname}:{cls_node.lineno}: error: class '{cls_node.name}' missing Cleanroom structural decorator (@singleton_type, @poly_type, @data_type, @variant, or @dataclass)"
            )

        is_service = any(d in ("singleton_type", "poly_type") for d in recognized_decs)

        # Validate class docstring contracts
        cls_doc = ast.get_docstring(cls_node)
        cls_invariants: set[str] = set()
        if cls_doc:
            d_errs, cls_invariants, _ = _check_docstring_contracts(
                cls_doc, fname, cls_node.name, cls_node.lineno, is_impl=is_impl
            )
            errors.extend(d_errs)
            if is_impl:
                for msg in _check_declarative_grounding(
                    cls_doc, fname, cls_node.name, cls_node.lineno
                ):
                    if strict_declarative:
                        errors.append(msg.replace(": procedural ", ": error: procedural ", 1))
                    elif warnings_out is not None:
                        warnings_out.append(msg.replace(": procedural ", ": warning: procedural ", 1))

        # Validate members
        for member in cls_node.body:
            if is_enum:
                if isinstance(member, (ast.Assign, ast.AnnAssign, ast.Expr)):
                    continue
            if (
                isinstance(member, ast.Expr)
                and isinstance(member.value, ast.Constant)
                and isinstance(member.value.value, str)
            ):
                continue
            if (
                isinstance(member, ast.Expr)
                and isinstance(member.value, ast.Constant)
                and member.value.value is ...
            ):
                continue
            if isinstance(member, ast.AnnAssign):
                continue
            if not isinstance(member, ast.FunctionDef):
                errors.append(
                    f"{fname}:{member.lineno}: error: unsupported member statement in class '{cls_node.name}': {type(member).__name__}"
                )
                continue

            # Method validation
            func = member
            m_decs: list[str] = []
            for d in func.decorator_list:
                if isinstance(d, ast.Name):
                    m_decs.append(d.id)
                elif isinstance(d, ast.Call) and isinstance(d.func, ast.Name):
                    m_decs.append(d.func.id)

            has_prop = "property" in m_decs
            has_op = "operation" in m_decs

            if is_service:
                if not (has_prop or has_op):
                    errors.append(
                        f"{fname}:{func.lineno}: error: service member '{cls_node.name}.{func.name}' must be decorated with either @property or @operation"
                    )
                elif has_prop and has_op:
                    errors.append(
                        f"{fname}:{func.lineno}: error: member '{cls_node.name}.{func.name}' cannot be decorated with both @property and @operation"
                    )
                if is_impl and cls_node.bases:
                    has_override = "override" in m_decs
                    has_test_only = "test_only" in m_decs
                    if not has_override and not has_test_only and warnings_out is not None:
                        warnings_out.append(
                            f"{fname}:{func.lineno}: warning: new member '{cls_node.name}.{func.name}' on implementing class should carry @override or @test_only"
                        )

            if has_prop:
                arg_names = [a.arg for a in func.args.args]
                if arg_names != ["self"]:
                    errors.append(
                        f"{fname}:{func.lineno}: error: @property '{cls_node.name}.{func.name}' must take strictly 'self'"
                    )

            if has_op:
                arg_names = [a.arg for a in func.args.args]
                if not arg_names or arg_names[0] != "self":
                    errors.append(
                        f"{fname}:{func.lineno}: error: @operation '{cls_node.name}.{func.name}' must take 'self' as first parameter"
                    )

            # Check parameter type annotations
            for arg in func.args.args:
                if arg.arg in ("self", "cls"):
                    continue
                if arg.annotation is None:
                    errors.append(
                        f"{fname}:{func.lineno}: error: parameter '{arg.arg}' of '{cls_node.name}.{func.name}' missing type annotation"
                    )

            # Check return type annotation
            if func.returns is None:
                errors.append(
                    f"{fname}:{func.lineno}: error: member '{cls_node.name}.{func.name}' missing return type annotation"
                )

            # Check method body is strictly ...
            m_body_stmts = [
                s
                for s in func.body
                if not (
                    isinstance(s, ast.Expr)
                    and isinstance(s.value, ast.Constant)
                    and isinstance(s.value.value, str)
                )
            ]
            if not (
                len(m_body_stmts) == 1
                and isinstance(m_body_stmts[0], ast.Expr)
                and isinstance(m_body_stmts[0].value, ast.Constant)
                and m_body_stmts[0].value.value is ...
            ):
                errors.append(
                    f"{fname}:{func.lineno}: error: member '{cls_node.name}.{func.name}' body must be strictly '...'"
                )

            # Validate method docstrings
            m_doc = ast.get_docstring(func)
            if m_doc:
                if (
                    is_impl
                    and is_service
                    and cls_node.bases
                    and "override" in m_decs
                    and re.search(r"(?m)^\s*PRECONDITIONS:\s*$", m_doc)
                ):
                    errors.append(
                        f"{fname}:{func.lineno}: error: Liskov violation: '@override' member '{cls_node.name}.{func.name}' cannot add new PRECONDITIONS:"
                    )
                d_errs, _, m_preconditions = _check_docstring_contracts(
                    m_doc,
                    fname,
                    f"{cls_node.name}.{func.name}",
                    func.lineno,
                    is_impl=is_impl,
                )
                errors.extend(d_errs)

                # Check invariant repetition in preconditions
                repeated = cls_invariants.intersection(m_preconditions)
                if repeated:
                    for rep in repeated:
                        errors.append(
                            f"{fname}:{func.lineno}: error: type invariant repeated as precondition in '{cls_node.name}.{func.name}': '{rep}'"
                        )
                if is_impl:
                    for msg in _check_declarative_grounding(
                        m_doc, fname, f"{cls_node.name}.{func.name}", func.lineno
                    ):
                        if strict_declarative:
                            errors.append(msg.replace(": procedural ", ": error: procedural ", 1))
                        elif warnings_out is not None:
                            warnings_out.append(msg.replace(": procedural ", ": warning: procedural ", 1))

    # 6. Hardcoded host file / ungrounded marker check in non-external specifications
    if not is_ext:
        ungrounded_pattern = re.compile(
            r"(?<![a-zA-Z0-9_])(\.cleanroom_role\.json|\.cleanroom_workspaces\.json|\.cleanroom_pending_work\.json|\.cleanroom_blame_buffer\.json|\.cleanroom\.log|\.git|cleanroom\.toml|cleanroom_roles\.toml|cleanroom_python_roles\.toml|MODULE\.bazel)(?![a-zA-Z0-9_])"
        )
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                start_line = getattr(node, "lineno", 1)
                for l_offset, line in enumerate(node.value.splitlines()):
                    if "autofab_files_ext." in line:
                        continue
                    m = ungrounded_pattern.search(line)
                    if m:
                        errors.append(
                            f"{fname}:{start_line + l_offset}: error: ungrounded file literal '{m.group(0)}'; host file conventions must be grounded via imported external boundary 'autofab_files_ext'"
                        )

    return errors


def main() -> int:
    args = sys.argv[1:]
    strict_declarative = False
    if "--strict-declarative" in args:
        strict_declarative = True
        args = [a for a in args if a != "--strict-declarative"]
    deps: list[Path] = []
    targets: list[Path] = []

    if "--" in args:
        dash_idx = args.index("--")
        pre_args = args[:dash_idx]
        post_args = args[dash_idx + 1 :]
        if "--deps" in pre_args:
            deps_idx = pre_args.index("--deps")
            deps = [Path(p) for p in pre_args[deps_idx + 1 :]]
        targets = [Path(p) for p in post_args]
    elif "--deps" in args:
        deps_idx = args.index("--deps")
        deps = [Path(p) for p in args[deps_idx + 1 :]]
    else:
        targets = [Path(p) for p in args]

    expanded_targets: list[Path] = []
    for t in targets:
        if t.is_dir():
            if (t / "parts").is_dir():
                expanded_targets.extend(sorted((t / "parts").glob("*/low/*.pyi")))
            elif (t / "low").is_dir():
                expanded_targets.extend(sorted((t / "low").glob("*.pyi")))
            else:
                expanded_targets.extend(sorted(t.glob("*/low/*.pyi")))
        else:
            expanded_targets.append(t)

    if not targets:
        for p in find_all_parts_dirs():
            expanded_targets.extend(sorted(p.glob("*/low/*.pyi")))

    all_errors: list[str] = []
    all_warnings: list[str] = []
    for f in expanded_targets:
        errs = lint_low_file(
            f,
            strict_declarative=strict_declarative,
            warnings_out=all_warnings,
        )
        all_errors.extend(errs)

    for warn in all_warnings:
        print(warn, file=sys.stderr)

    if all_errors:
        for err in all_errors:
            print(err, file=sys.stderr)
        print(
            f"\n[FAIL] Found {len(all_errors)} low-level specification errors.",
            file=sys.stderr,
        )
        return 1

    print(
        f"[OK] {len(expanded_targets)} low-level specifications passed structural & contract lint."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
