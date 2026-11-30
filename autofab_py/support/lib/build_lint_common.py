"""Shared BUILD-file maintenance for the lib_lint and test_lint fixers.

Both linters ensure a module's BUILD entry exists and is configured with the
known dependency set (spec-graph-derived, passed via --deps): they create the
BUILD file when missing, add the pyright load statement when missing, add the
named rule target when missing, and add any missing pyright_deps (add-only:
existing entries, including extras, are left in place). The dependency set is
closed over the sibling-module imports (local_imports / transitive_closure),
so pyright_deps cover every module the target's files import, directly or
transitively. Future checks slot in as pure-report errors (exit 1) rather
than fixes.

The linters write the BUILD file directly; the sandbox contract permits
verification to maintain a node's silent sources (see specs/high/sandbox.md).
"""

import ast
import io
import os
import re
import subprocess
import sys
import tokenize
from pathlib import Path
from typing import NamedTuple, Optional, Sequence, Tuple


def load_line(names: Sequence[str]) -> str:
    """A pyright load statement loading the given names."""
    return (
        'load("//bin:pyright_library.bzl", '
        + ", ".join('"%s"' % n for n in names)
        + ")"
    )


def package_of(build_path: str) -> str:
    """The Bazel package of a BUILD file path (its directory)."""
    d = os.path.dirname(build_path)
    if d.startswith("/"):
        ws = find_workspace_root(d)
        if d.startswith(ws):
            d = os.path.relpath(d, ws)
    return d.lstrip("./") or ""


def module_stem(module_path: str) -> str:
    """The module's target name: its file stem (module.py -> module)."""
    base = os.path.basename(module_path)
    return base[:-3] if base.endswith(".py") else base


def module_file(module_path: str) -> str:
    """The module's file name (the srcs entry)."""
    return os.path.basename(module_path)


def label_target(label: str) -> str:
    """The target name of a label (//pkg:name or :name -> name)."""
    return label.split(":")[-1]


def read_text(path: str) -> str:
    """Read a file's content."""
    with open(path, encoding="utf-8") as f:
        return f.read()


def write_text(path: str, text: str) -> None:
    """Write a file's content if changed."""
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                if f.read() == text:
                    return
        except OSError:
            pass
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _render_list(values: list[str]) -> str:
    """Render a Starlark string list, one entry per line."""
    if not values:
        return "[]"
    body = ",\n        ".join('"' + v + '"' for v in values)
    return "[\n        " + body + ",\n    ]"


def _render_expr_list(values: Sequence[str]) -> str:
    """Render a Starlark list of expressions or labels, one entry per line."""
    if not values:
        return "[]"
    rendered: list[str] = []
    for v in values:
        v_s = v.strip()
        if (
            (v_s.startswith('"') and v_s.endswith('"'))
            or (v_s.startswith("'") and v_s.endswith("'"))
            or v_s.startswith("requirement(")
        ):
            rendered.append(v_s)
        else:
            rendered.append('"' + v_s + '"')
    body = ",\n        ".join(rendered)
    return "[\n        " + body + ",\n    ]"


def _attr_list(block: str, attr: str) -> list[str]:
    """Parse an `attr = [ ... ]` string list from a rule block."""
    m = re.search(r"\b" + re.escape(attr) + r"\s*=\s*\[", block)
    if not m:
        return []
    j = block.find("]", m.end() - 1)
    if j == -1:
        return []
    return re.findall(r'"([^"]*)"', block[m.end() : j])


def _attr_expr_list(block: str, attr: str) -> list[str]:
    """Parse an `attr = [ ... ]` list preserving expressions like requirement("foo")."""
    m = re.search(r"\b" + re.escape(attr) + r"\s*=\s*\[", block)
    if not m:
        return []
    j = block.find("]", m.end() - 1)
    if j == -1:
        return []
    content = block[m.end() : j]
    tokens = re.findall(r'requirement\([^)]+\)|"[^"]*"|\'[^\']*\'', content)
    return [t.strip() for t in tokens if t.strip()]


def _set_attr_list(block: str, attr: str, values: list[str]) -> str:
    """Return the block with attr's list replaced by values (inserted when
    the attribute is absent, after the srcs list or the name line)."""
    rendered = attr + " = " + _render_list(values)
    m = re.search(r"\b" + re.escape(attr) + r"\s*=\s*\[", block)
    if m:
        j = block.find("]", m.end() - 1)
        return block[: m.start()] + rendered + block[j + 1 :]
    m2 = re.search(r"(\bsrcs\s*=\s*\[[^\]]*\]\s*,?)", block)
    if m2:
        srcs_part = m2.group(1).rstrip()
        if not srcs_part.endswith(","):
            srcs_part += ","
        return (
            block[: m2.start()]
            + srcs_part
            + "\n    "
            + rendered
            + ","
            + block[m2.end() :]
        )
    m3 = re.search(r'(\bname\s*=\s*"[^"]*"\s*,?)', block)
    if m3:
        name_part = m3.group(1).rstrip()
        if not name_part.endswith(","):
            name_part += ","
        return (
            block[: m3.start()]
            + name_part
            + "\n    "
            + rendered
            + ","
            + block[m3.end() :]
        )
    return block


def _set_attr_expr_list(block: str, attr: str, values: Sequence[str]) -> str:
    """Return the block with attr's list replaced by expression values."""
    rendered = attr + " = " + _render_expr_list(values)
    m = re.search(r"\b" + re.escape(attr) + r"\s*=\s*\[", block)
    if m:
        j = block.find("]", m.end() - 1)
        return block[: m.start()] + rendered + block[j + 1 :]
    m2 = re.search(r"(\bsrcs\s*=\s*\[[^\]]*\]\s*,?)", block)
    if m2:
        srcs_part = m2.group(1).rstrip()
        if not srcs_part.endswith(","):
            srcs_part += ","
        return (
            block[: m2.start()]
            + srcs_part
            + "\n    "
            + rendered
            + ","
            + block[m2.end() :]
        )
    m3 = re.search(r'(\bname\s*=\s*"[^"]*"\s*,?)', block)
    if m3:
        name_part = m3.group(1).rstrip()
        if not name_part.endswith(","):
            name_part += ","
        return (
            block[: m3.start()]
            + name_part
            + "\n    "
            + rendered
            + ","
            + block[m3.end() :]
        )
    return block


def _find_block(text: str, rule: str, name: str) -> Optional[Tuple[int, int]]:
    """Return (start, end) offsets of the named rule block, or None."""
    m = re.search(
        r"\b" + re.escape(rule) + r"\(\s*name\s*=\s*\"" + re.escape(name) + r"\"",
        text,
    )
    if not m:
        return None
    i = text.find("(", m.start())
    depth = 0
    while i < len(text):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return (m.start(), i + 1)
        i += 1
    return None


def ensure_load(text: str, names: Sequence[str]) -> str:
    """Return text whose load statement for //bin:pyright_library.bzl loads
    every name in names: the statement is added at the top when absent, and
    missing names are added to an existing statement for the file."""
    m = re.search(r'load\(\s*"//bin:pyright_library\.bzl"\s*,\s*([^)]*)\)', text)
    if m:
        loaded = [n.strip().strip('"') for n in m.group(1).split(",") if n.strip()]
        missing = [n for n in names if n not in loaded]
        if not missing:
            return text
        line = load_line(loaded + missing)
        return text[: m.start()] + line + text[m.end() :]
    return load_line(names) + "\n" + text


def ensure_pip_load(text: str) -> str:
    """Ensure load("@pip//:requirements.bzl", "requirement") exists in text."""
    if 'load("@pip//:requirements.bzl", "requirement")' in text:
        return text
    m = re.search(r"load\([^)]*\)\n", text)
    if m:
        idx = m.end()
        return (
            text[:idx] + 'load("@pip//:requirements.bzl", "requirement")\n' + text[idx:]
        )
    return 'load("@pip//:requirements.bzl", "requirement")\n' + text


def parse_spec_build_dependencies(spec_path: str) -> list[str]:
    """Parse dependencies declared under ## Build Dependencies in a .pyi spec.

    Returns a list of Starlark expressions to include in the target's deps = [...],
    such as 'requirement("openai")' or '@repo//:target'.
    """
    if not os.path.isfile(spec_path):
        return []
    try:
        with open(spec_path, "r", encoding="utf-8") as f:
            content = f.read()
    except OSError:
        return []

    m = re.search(r"^##\s+Build Dependencies\s*$", content, re.MULTILINE)
    if not m:
        return []

    start = m.end()
    rest = content[start:]
    end_m = re.search(r"^##\s+", rest, re.MULTILINE)
    sec_text = rest[: end_m.start()] if end_m else rest

    doc_end = re.search(r"'''|\"\"\"", sec_text)
    if doc_end:
        sec_text = sec_text[: doc_end.start()]

    deps: list[str] = []
    for line in sec_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        bullet_m = re.match(r"^-\s*(.*)$", stripped)
        if bullet_m:
            item = bullet_m.group(1).strip().strip("`").strip()
            if item and item.lower() not in ("(none)", "none", "[]"):
                deps.append(item)
        elif stripped.lower() in ("(none)", "none", "[]"):
            continue
    return deps


def find_workspace_root(start_path: str = ".") -> str:
    """Find the workspace root directory by looking for configuration files or .git."""
    cur = os.path.abspath(start_path)
    if os.path.isfile(cur):
        cur = os.path.dirname(cur)
    while cur and cur != os.path.dirname(cur):
        if (
            os.path.isfile(os.path.join(cur, "cleanroom.toml"))
            or os.path.isfile(os.path.join(cur, "pyproject.toml"))
            or os.path.isfile(os.path.join(cur, "cleanroom_roles.toml"))
            or os.path.isdir(os.path.join(cur, ".git"))
        ):
            return cur
        cur = os.path.dirname(cur)
    return os.path.abspath(".")


def _parse_build_targets(build_file_path: str) -> dict[str, list[str]]:
    """Parse a declarative Bazel BUILD file and return a mapping of target names to module_deps/deps."""
    if not os.path.isfile(build_file_path):
        return {}
    try:
        content = read_text(build_file_path)
        tree = ast.parse(content, filename=build_file_path)
    except (OSError, SyntaxError):
        return {}

    targets: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            target_name: Optional[str] = None
            deps: list[str] = []
            for kw in call.keywords:
                if (
                    kw.arg == "name"
                    and isinstance(kw.value, ast.Constant)
                    and isinstance(kw.value.value, str)
                ):
                    target_name = kw.value.value
                elif kw.arg in ("module_deps", "unit_deps", "deps") and isinstance(
                    kw.value, (ast.List, ast.Tuple)
                ):
                    for elt in kw.value.elts:
                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                            deps.append(elt.value)
            if (
                target_name is None
                and call.args
                and isinstance(call.args[0], ast.Constant)
                and isinstance(call.args[0].value, str)
            ):
                target_name = call.args[0].value
            if target_name:
                targets[target_name] = deps
    return targets


def parse_package_build_dependencies(
    pkg_build_path: str,
    target_name: str,
    resolve_cross_package: bool = False,
    workspace_root: Optional[str] = None,
) -> Optional[list[str]]:
    """Parse the direct and transitive dependencies for target_name from the package BUILD.bazel.

    If resolve_cross_package is False, only sibling dependencies within the package are followed.
    If resolve_cross_package is True, cross-package dependencies are also followed across package BUILD files.
    Returns None if pkg_build_path does not exist or target_name is not defined in it.
    """
    if not os.path.isfile(pkg_build_path):
        return None

    target_map = _parse_build_targets(pkg_build_path)
    if target_name not in target_map:
        return None

    if workspace_root is None:
        workspace_root = find_workspace_root(pkg_build_path)

    visited: set[tuple[str, str]] = set()
    queue: list[tuple[str, str]] = [(pkg_build_path, target_name)]
    resolved: list[str] = []
    seen: set[str] = set()

    parsed_files: dict[str, dict[str, list[str]]] = {
        os.path.abspath(pkg_build_path): target_map
    }

    while queue:
        cur_bpath, cur_target = queue.pop(0)
        norm_bpath = os.path.abspath(cur_bpath)
        key = (norm_bpath, cur_target)
        if key in visited:
            continue
        visited.add(key)

        if norm_bpath not in parsed_files:
            parsed_files[norm_bpath] = _parse_build_targets(norm_bpath)

        curr_targets = parsed_files[norm_bpath]
        if cur_target not in curr_targets:
            continue

        curr_deps = curr_targets[cur_target]
        curr_pkg = package_of(cur_bpath)

        for d in curr_deps:
            if not d:
                continue
            canonical_label = d
            if d.startswith(":"):
                canonical_label = f"//{curr_pkg}{d}" if curr_pkg else d
                sibling_name = d[1:]
                queue.append((cur_bpath, sibling_name))
            elif d.startswith("//"):
                raw = d[2:]
                pkg_part, target_part = (
                    raw.split(":", 1) if ":" in raw else (raw, os.path.basename(raw))
                )
                if pkg_part == curr_pkg:
                    queue.append((cur_bpath, target_part))
                elif resolve_cross_package:
                    other_bpath = os.path.join(workspace_root, pkg_part, "BUILD.bazel")
                    if os.path.isfile(other_bpath):
                        queue.append((other_bpath, target_part))
            else:
                canonical_label = f":{d}"
                queue.append((cur_bpath, d))

            if canonical_label not in seen:
                seen.add(canonical_label)
                resolved.append(canonical_label)

    return resolved


def _dep_sort_key(label: str) -> tuple[int, str]:
    """Sort key: lifecycle first, then other cross-package labels, then sibling labels."""
    if "lifecycle" in label:
        return (0, label)
    if label.startswith("//"):
        return (1, label)
    return (2, label)


def _new_target(
    rule: str,
    stem: str,
    srcs: str,
    deps: list[str],
    package: str,
    target_deps: Optional[Sequence[str]] = None,
) -> str:
    """A new rule block: name, srcs, deps (external deps), pyright_deps (the known deps), and public visibility."""
    if rule == "pyright_library":
        want = [
            d if (d.startswith("//") or d.startswith(":")) else (":" + d) for d in deps
        ]
    else:
        want = [
            d if d.startswith("//") else ("//" + package + ":" + d.lstrip(":"))
            for d in deps
        ]
    want = sorted(set(want), key=_dep_sort_key)
    rendered_deps = _render_expr_list(target_deps or [])
    if rule == "pyright_test":
        target_str = (
            rule + '(\n    name = "' + stem + '",\n    srcs = ["' + srcs + '"],\n'
        )
        if target_deps:
            target_str += "    deps = " + rendered_deps + ",\n"
        target_str += "    pyright_deps = " + _render_list(want) + ",\n)\n"
        return target_str
    return (
        rule + "(\n"
        '    name = "' + stem + '",\n'
        '    srcs = ["' + srcs + '"],\n'
        "    deps = " + rendered_deps + ",\n"
        "    pyright_deps = " + _render_list(want) + ",\n"
        '    visibility = ["//visibility:public"],\n'
        ")\n"
    )


def ensure_target(
    text: str,
    rule: str,
    stem: str,
    srcs: str,
    deps: list[str],
    package: str,
    target_deps: Optional[Sequence[str]] = None,
    exact_deps: bool = False,
) -> str:
    """Return text with the named rule target present and its pyright_deps
    and deps covering the known deps. When exact_deps is True, pyright_deps
    is generated wholly from deps instead of merging add-only."""
    if exact_deps:
        want_list = []
        for d in deps:
            if d.startswith("//"):
                if (
                    rule == "pyright_library"
                    and package
                    and d.startswith("//" + package + ":")
                ):
                    want_list.append(":" + d.split(":")[-1])
                else:
                    want_list.append(d)
            elif d.startswith(":"):
                if rule == "pyright_test" and package:
                    want_list.append("//" + package + ":" + d.lstrip(":"))
                else:
                    want_list.append(d)
            else:
                if rule == "pyright_test" and package:
                    want_list.append("//" + package + ":" + d)
                else:
                    want_list.append(":" + d)
        want = sorted(set(want_list), key=_dep_sort_key)
    else:
        want = [
            d if d.startswith("//") else ("//" + package + ":" + d.lstrip(":"))
            for d in deps
        ]
    span = _find_block(text, rule, stem)
    if span is None:
        if not text.endswith("\n"):
            text += "\n"
        return (
            text
            + "\n"
            + _new_target(rule, stem, srcs, want, package, target_deps=target_deps)
        )
    start, end = span
    block = text[start:end]
    if exact_deps:
        block = _set_attr_list(block, "pyright_deps", want)
        if target_deps is not None:
            block = _set_attr_expr_list(block, "deps", target_deps)
        if rule != "pyright_test" and "visibility" not in block:
            block = _set_attr_list(block, "visibility", ["//visibility:public"])
        return text[:start] + block + text[end:]

    existing = _attr_list(block, "pyright_deps")
    # Canonical labels for the expected deps: a same-name entry in the wrong
    # package is replaced by the canonical label (the deps live in the given
    # package — the lib package for tests, the BUILD's own package for libs);
    # extras (names not expected) are preserved.
    new_list = list(existing)
    for w in want:
        if w in new_list:
            continue
        replaced = False
        for i, e in enumerate(new_list):
            if label_target(e) == label_target(w):
                new_list[i] = w
                replaced = True
                break
        if not replaced:
            new_list.append(w)
    if new_list != existing:
        block = _set_attr_list(block, "pyright_deps", new_list)

    if target_deps is not None:
        existing_deps = _attr_expr_list(block, "deps")
        new_deps = list(existing_deps)
        for td in target_deps:
            td_clean = td.strip()
            if td_clean not in new_deps and ('"' + td_clean + '"') not in new_deps:
                new_deps.append(td_clean)
        if new_deps != existing_deps or (
            "deps" not in block and (target_deps or rule != "pyright_test")
        ):
            block = _set_attr_expr_list(block, "deps", new_deps)

    if rule != "pyright_test" and "visibility" not in block:
        block = _set_attr_list(block, "visibility", ["//visibility:public"])
    return text[:start] + block + text[end:]


def format_syntax_error(
    file_path: str,
    e: SyntaxError,
    content: Optional[str] = None,
) -> str:
    """Format a SyntaxError with line number, column offset, surrounding context, and a caret pointer."""
    line = e.lineno if e.lineno is not None else 1
    col = e.offset if e.offset is not None else 1
    header = f"{file_path}:{line}:{col}: error: syntax error: {e.msg}"

    lines: list[str] = []
    if content is not None:
        lines = content.splitlines()
    elif os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            pass

    if not lines or line < 1 or line > len(lines):
        if e.text:
            return f"{header}\n  >>> {e.text.rstrip()}"
        return header

    start = max(1, line - 3)
    end = min(len(lines), line + 3)
    gutter_width = max(len(str(end)), 4)

    diagnostic_lines = [header]
    for cur in range(start, end + 1):
        raw_line = lines[cur - 1]
        expanded_line = raw_line.expandtabs(4)
        if cur == line:
            prefix = f"> {cur:{gutter_width}d} | "
            diagnostic_lines.append(f"{prefix}{expanded_line}")
            if e.offset is not None and e.offset >= 1:
                prefix_col_width = len(prefix)
                col_offset = len(raw_line[: e.offset - 1].expandtabs(4))
                indent = prefix_col_width + col_offset
                diagnostic_lines.append(f"{' ' * indent}^")
        else:
            prefix = f"  {cur:{gutter_width}d} | "
            diagnostic_lines.append(f"{prefix}{expanded_line}")

    return "\n".join(diagnostic_lines)


def check_syntax(file_path: str) -> list[str]:
    """Check that a file contains valid Python syntax.
    Returns formatted error messages with line context and carets for any SyntaxError encountered."""
    errors: list[str] = []
    content: Optional[str] = None
    if os.path.exists(file_path):
        try:
            with open(file_path, encoding="utf-8") as f:
                content = f.read()
        except OSError:
            return errors
    elif "\n" in file_path or file_path.strip().startswith(
        ("import ", "from ", "def ", "class ", "#")
    ):
        content = file_path
        file_path = "<string>"
    else:
        return errors

    try:
        compile(content, file_path, "exec")
        ast.parse(content, filename=file_path)
    except SyntaxError as e:
        errors.append(format_syntax_error(file_path, e, content))
    except OSError:
        return errors

    # Strict plane separation: prohibit specification slugs in code artifacts
    try:
        from . import slug_lint
    except ImportError:
        import slug_lint  # type: ignore
    errors.extend(slug_lint.check_no_slug_references(content, file_path))

    return errors


def local_imports(modules_dir: str, file_path: str) -> list[str]:
    """The sibling module names a file imports: the last dotted component of
    each top-level or relative import that names a module file (`<name>.py`)
    in modules_dir. Stdlib/third-party and non-local imports are dropped; a
    missing or unparsable file yields no imports."""
    result: list[str] = []
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except OSError:
        return result
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                _add_local(modules_dir, alias.name, result)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                _add_local(modules_dir, node.module, result)
            else:
                # A relative import of the package's own modules
                # (`from . import x`): the imported names are the modules.
                for alias in node.names:
                    _add_local(modules_dir, alias.name, result)
    return sorted(result)


def _add_local(modules_dir: str, dotted: str, result: list[str]) -> None:
    """Add dotted's last component to result when it names a module file in
    modules_dir (and is not already present)."""
    name = dotted.split(".")[-1]
    if (
        name
        and os.path.isfile(os.path.join(modules_dir, name + ".py"))
        and name not in result
    ):
        result.append(name)


def transitive_closure(modules_dir: str, roots: list[str]) -> list[str]:
    """The transitive closure of sibling-module imports reachable from the
    root module names: BFS over each module's local imports (per
    local_imports), so every module the roots import from the same directory
    — directly or transitively — is included. Missing files and cycles are
    handled; the result is sorted."""
    seen: set[str] = set()
    queue = list(roots)
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        if name.startswith("//"):
            continue
        path = os.path.join(modules_dir, name + ".py")
        for dep in local_imports(modules_dir, path):
            if dep not in seen:
                queue.append(dep)
    return sorted(seen)


def check_sibling_imports(modules_dir: str, file_path: str) -> list[str]:
    """Check that any imports of sibling modules in modules_dir use relative syntax.
    Returns a list of error messages for any non-relative imports."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except OSError:
        return errors
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name.split(".")[-1]
                if name and os.path.isfile(os.path.join(modules_dir, name + ".py")):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: import of sibling module '{alias.name}' must be relative (use 'from .{name} import ...')"
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                name = node.module.split(".")[-1]
                if name and os.path.isfile(os.path.join(modules_dir, name + ".py")):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: import of sibling module '{node.module}' must be relative (use 'from .{name} import ...')"
                    )
    return errors


def check_cross_part_imports(modules_dir: str, file_path: str) -> list[str]:
    """Check that non-sibling, non-stdlib imports of parts components use full package paths."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except (OSError, SyntaxError):
        return errors

    stdlib = getattr(sys, "stdlib_module_names", set()) | {
        "framework",
        "support",
        "lifecycle",
        "pretense",
        "typing_extensions",
        "pytest",
    }

    build_path = os.path.join(modules_dir, "BUILD.bazel")
    import_map, _, sibling_stems = build_module_resolution_map(
        build_path, modules_dir, []
    )

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod_name = alias.name
                if mod_name == "parts" or mod_name.startswith("parts."):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: bare 'parts' imports are disallowed; must use full package scope"
                    )
                root_stem = mod_name.split(".")[0]
                if root_stem in stdlib or root_stem in sibling_stems:
                    continue
                if root_stem in import_map:
                    canonical_path = import_map[root_stem]
                    if ".parts." in canonical_path and not mod_name.startswith(
                        canonical_path.rsplit(".", 1)[0]
                    ):
                        errors.append(
                            f"{file_path}:{node.lineno}: error: bare import of cross-part module '{mod_name}' is not allowed; must use full package path 'import {canonical_path}'"
                        )
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                if node.module == "parts" or node.module.startswith("parts."):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: bare 'parts' imports are disallowed; must use full package scope"
                    )
                root_stem = node.module.split(".")[0]
                if root_stem in stdlib or root_stem in sibling_stems:
                    continue
                if root_stem in import_map:
                    canonical_path = import_map[root_stem]
                    if ".parts." in canonical_path and not node.module.startswith(
                        canonical_path.rsplit(".", 1)[0]
                    ):
                        errors.append(
                            f"{file_path}:{node.lineno}: error: bare import of cross-part module '{node.module}' is not allowed; must use full package path 'from {canonical_path} import ...'"
                        )
    return errors


def check_impl_imports(file_path: str) -> list[str]:
    """Check that non-assembly library modules do not import any Impl classes or *_impl modules.
    Only assembly modules (*_asm.py) are permitted to import implementation classes or modules."""
    errors: list[str] = []
    base = os.path.basename(file_path)
    if not base.endswith(".py") or base.endswith("_asm.py"):
        return errors
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except OSError:
        return errors
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name.split(".")[-1]
                if name.endswith("Impl") or name.endswith("_impl"):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: non-assembly module must not import implementation class or module '{alias.name}'"
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mod_parts = node.module.split(".")
                if any(p.endswith("_impl") for p in mod_parts):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: non-assembly module must not import from implementation module '{node.module}'"
                    )
            for alias in node.names:
                if alias.name.endswith("Impl") or alias.name.endswith("_impl"):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: non-assembly module must not import implementation class or module '{alias.name}'"
                    )
        elif isinstance(node, ast.Call):
            func = node.func
            is_import_call = False
            if isinstance(func, ast.Name) and func.id == "__import__":
                is_import_call = True
            elif (
                isinstance(func, ast.Attribute)
                and func.attr == "import_module"
                and isinstance(func.value, ast.Name)
                and func.value.id == "importlib"
            ):
                is_import_call = True
            if is_import_call and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                    if any(
                        p.endswith("_impl") for p in arg0.value.split(".")
                    ) or arg0.value.endswith("Impl"):
                        errors.append(
                            f"{file_path}:{node.lineno}: error: non-assembly module must not dynamically import implementation module '{arg0.value}'"
                        )
            if isinstance(func, ast.Attribute):
                if func.attr in (
                    "SourceFileLoader",
                    "spec_from_file_location",
                    "spec_from_loader",
                ):
                    if node.args:
                        arg0 = node.args[0]
                        if isinstance(arg0, ast.Constant) and isinstance(
                            arg0.value, str
                        ):
                            if any(
                                p.endswith("_impl") for p in arg0.value.split(".")
                            ) or arg0.value.endswith("Impl"):
                                errors.append(
                                    f"{file_path}:{node.lineno}: error: non-assembly module must not dynamically load implementation module '{arg0.value}'"
                                )
                elif func.attr == "get":
                    val = func.value
                    is_sys_mod = (
                        isinstance(val, ast.Attribute)
                        and val.attr == "modules"
                        and isinstance(val.value, ast.Name)
                        and val.value.id == "sys"
                    ) or (isinstance(val, ast.Name) and val.id == "modules")
                    if is_sys_mod and node.args:
                        arg0 = node.args[0]
                        if isinstance(arg0, ast.Constant) and isinstance(
                            arg0.value, str
                        ):
                            if any(
                                p.endswith("_impl") for p in arg0.value.split(".")
                            ) or arg0.value.endswith("Impl"):
                                errors.append(
                                    f"{file_path}:{node.lineno}: error: non-assembly module must not access implementation module via sys.modules '{arg0.value}'"
                                )
                elif func.attr == "__initialize__":
                    val = func.value
                    target_name = getattr(val, "id", getattr(val, "attr", ""))
                    if not target_name.endswith("_asm"):
                        errors.append(
                            f"{file_path}:{node.lineno}: error: non-assembly module must not invoke foreign '__initialize__'; only assembly modules (*_asm.py) may initialize constituents"
                        )
            elif (
                isinstance(func, ast.Name)
                and func.id == "hasattr"
                and len(node.args) >= 2
            ):
                arg0 = node.args[0]
                arg1 = node.args[1]
                target_name = getattr(arg0, "id", getattr(arg0, "attr", ""))
                if (
                    isinstance(arg1, ast.Constant)
                    and arg1.value == "__initialize__"
                    and not target_name.endswith("_asm")
                ):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: non-assembly module must not probe for foreign '__initialize__'"
                    )
        elif isinstance(node, ast.Subscript):
            val = node.value
            is_sys_mod = (
                isinstance(val, ast.Attribute)
                and val.attr == "modules"
                and isinstance(val.value, ast.Name)
                and val.value.id == "sys"
            ) or (isinstance(val, ast.Name) and val.id == "modules")
            if is_sys_mod:
                sl = node.slice
                if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
                    if any(
                        p.endswith("_impl") for p in sl.value.split(".")
                    ) or sl.value.endswith("Impl"):
                        errors.append(
                            f"{file_path}:{node.lineno}: error: non-assembly module must not access implementation module via sys.modules '{sl.value}'"
                        )
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Subscript):
                    val = target.value
                    is_sys_mod = (
                        isinstance(val, ast.Attribute)
                        and val.attr == "modules"
                        and isinstance(val.value, ast.Name)
                        and val.value.id == "sys"
                    ) or (isinstance(val, ast.Name) and val.id == "modules")
                    if is_sys_mod:
                        sl = target.slice
                        if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
                            if any(
                                p.endswith("_impl") for p in sl.value.split(".")
                            ) or sl.value.endswith("Impl"):
                                errors.append(
                                    f"{file_path}:{node.lineno}: error: non-assembly module must not assign implementation module to sys.modules '{sl.value}'"
                                )
    return errors


def check_singleton_registration(file_path: str) -> list[str]:
    """Check that implementation modules only register singletons defined in the module itself."""
    errors: list[str] = []
    base = os.path.basename(file_path)
    if not base.endswith(".py") or base.endswith("_asm.py"):
        return errors
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except (OSError, SyntaxError):
        return errors

    defined_classes: set[str] = {
        node.name for node in tree.body if isinstance(node, ast.ClassDef)
    }

    init_func_nodes: set[ast.AST] = {
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "__initialize__"
    }

    # Top-level invocation of __initialize__ or _initialize_ is prohibited
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call_id = ""
            if isinstance(node.value.func, ast.Name):
                call_id = node.value.func.id
            elif isinstance(node.value.func, ast.Attribute):
                call_id = node.value.func.attr
            if call_id in ("__initialize__", "_initialize_"):
                errors.append(
                    f"{file_path}:{node.lineno}: error: top-level invocation of '{call_id}()' is prohibited; lifecycle registration is invoked by test harnesses or runtime entry points, never at module import time"
                )

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and func.attr == "register_singleton":
                is_inside_init = any(
                    any(c is node for c in ast.walk(ifn)) for ifn in init_func_nodes
                )
                if not is_inside_init:
                    errors.append(
                        f"{file_path}:{node.lineno}: error: 'register_singleton' must only be called inside the auto-generated '__initialize__' function"
                    )
                if node.args:
                    arg0 = node.args[0]
                    if isinstance(arg0, ast.Name):
                        if arg0.id not in defined_classes:
                            errors.append(
                                f"{file_path}:{node.lineno}: error: implementation module must not register singleton '{arg0.id}' not defined in this module"
                            )
                    elif isinstance(arg0, ast.Attribute):
                        errors.append(
                            f"{file_path}:{node.lineno}: error: implementation module must not register foreign singleton '{ast.unparse(arg0)}'"
                        )
    return errors


def check_lib_structure(file_path: str) -> list[str]:
    """Check that library modules do not contain test runner boilerplate."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return errors
    if "unittest.main()" in text:
        errors.append(
            f"{file_path}: error: library module must not call 'unittest.main()'; test runners belong in test modules only"
        )
    try:
        tree = ast.parse(text, filename=file_path)
        base_name = os.path.basename(file_path)
        is_impl = base_name.endswith("_impl.py") or base_name.endswith("_asm.py")
        if base_name.endswith("_impl.py"):
            has_singleton_dec = any(
                isinstance(node, ast.ClassDef)
                and any(
                    (isinstance(d, ast.Name) and d.id in ("singleton", "singleton_type"))
                    or (isinstance(d, ast.Attribute) and d.attr in ("singleton", "singleton_type"))
                    or (
                        isinstance(d, ast.Call)
                        and (
                            (isinstance(d.func, ast.Name) and d.func.id in ("singleton", "singleton_type"))
                            or (isinstance(d.func, ast.Attribute) and d.func.attr in ("singleton", "singleton_type"))
                        )
                    )
                    for d in node.decorator_list
                )
                for node in tree.body
            )
            has_singleton = any(
                isinstance(node, ast.ClassDef)
                and (
                    any(
                        ast.unparse(b) in ("Singleton", "lifecycle.Singleton")
                        for b in node.bases
                    )
                    or any(
                        (
                            isinstance(item, ast.Assign)
                            and any(
                                getattr(t, "id", "") == "tier" for t in item.targets
                            )
                        )
                        or (
                            isinstance(item, ast.AnnAssign)
                            and getattr(item.target, "id", "") == "tier"
                        )
                        for item in node.body
                    )
                )
                for node in tree.body
            )
            has_init = any(
                (
                    isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and node.name in ("__initialize__", "_initialize_")
                )
                or (
                    isinstance(node, ast.Assign)
                    and any(getattr(t, "id", "") in ("__initialize__", "_initialize_") for t in node.targets)
                )
                for node in tree.body
            )
            if has_singleton and not has_singleton_dec and not has_init:
                errors.append(
                    f"{file_path}: error: implementation class implements a singleton protocol or declares 'tier' but is missing '@singleton' decorator"
                )
    except Exception:
        pass
    return errors


def extract_asm_constituents(spec_file: str) -> list[str]:
    """Extract constituent module stems declared under CONSTITUENTS: in an assembly specification."""
    constituents: list[str] = []
    if not spec_file or not os.path.isfile(spec_file):
        return constituents
    try:
        with open(spec_file, "r", encoding="utf-8") as f:
            content = f.read()
        tree = ast.parse(content, filename=spec_file)
        for node in ast.walk(tree):
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == "__initialize__"
            ):
                doc = ast.get_docstring(node)
                if doc and "CONSTITUENTS:" in doc:
                    in_constituents = False
                    for line in doc.splitlines():
                        sline = line.strip()
                        if sline == "CONSTITUENTS:":
                            in_constituents = True
                        elif in_constituents:
                            if sline.startswith("- "):
                                constituents.append(sline[2:].strip())
                            elif sline.endswith(":") and not sline.startswith("-"):
                                in_constituents = False
    except Exception:
        pass
    return constituents


def check_asm_structure(module_path: str, spec_file: Optional[str] = None) -> list[str]:
    """Check that assembly modules define CONSTITUENTS and __initialize__, matching spec_file."""
    errors: list[str] = []
    base = os.path.basename(module_path)
    if not base.endswith("_asm.py") or not os.path.exists(module_path):
        return errors

    try:
        with open(module_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=module_path)
    except (OSError, SyntaxError, UnicodeDecodeError):
        return errors

    actual_constituents: Optional[list[str]] = None
    has_initialize = False
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "CONSTITUENTS":
                    if isinstance(node.value, (ast.Tuple, ast.List)):
                        actual_constituents = [
                            elt.id
                            for elt in node.value.elts
                            if isinstance(elt, ast.Name)
                        ]
                elif isinstance(t, ast.Name) and t.id in ("__initialize__", "_initialize_"):
                    has_initialize = True
        elif (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name in ("__initialize__", "_initialize_")
        ):
            has_initialize = True

    # If assembly defines CONSTITUENTS, automatic reflection handles initialization
    if actual_constituents is not None:
        has_initialize = True

    if actual_constituents is None:
        errors.append(
            f"{module_path}: error: assembly module must define 'CONSTITUENTS'"
        )
    elif not actual_constituents:
        errors.append(f"{module_path}: error: assembly CONSTITUENTS must not be empty")

    if not has_initialize:
        errors.append(
            f"{module_path}: error: assembly module must define '__initialize__'"
        )

    if spec_file and os.path.isfile(spec_file) and actual_constituents is not None:
        expected = extract_asm_constituents(spec_file)
        missing = [c for c in expected if c not in actual_constituents]
        if missing:
            msg = ", ".join(sorted(missing))
            errors.append(
                f"{module_path}: error: assembly CONSTITUENTS is missing declared constituent(s): {msg}"
            )
    return errors


FRAMEWORK_DECORATORS = {
    "singleton_type",
    "poly_type",
    "data_type",
    "variant",
}

ALLOWED_FRAMEWORK_IMPORTS = {
    "operation",
    "override",
}


def _extract_decorator_name(dec: ast.expr) -> Optional[str]:
    if isinstance(dec, ast.Name):
        return dec.id
    if isinstance(dec, ast.Attribute):
        return dec.attr
    if isinstance(dec, ast.Call):
        return _extract_decorator_name(dec.func)
    return None


def check_framework_imports(file_path: str) -> list[str]:
    """Check that library modules do not use deprecated bare 'framework' imports.
    Framework decorators and constructs should be imported from 'support.lib.framework'."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except OSError:
        return errors

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "framework":
                    errors.append(
                        f"{file_path}:{node.lineno}: error: bare 'import framework' is deprecated; "
                        f"import from 'support.lib.framework' instead"
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.module == "framework":
                errors.append(
                    f"{file_path}:{node.lineno}: error: bare 'from framework' is deprecated; "
                    f"import from 'support.lib.framework' instead"
                )

    return errors


def check_dataclass_stubs(file_path: str) -> list[str]:
    """Check that dataclasses in library modules declare fields as class attributes,
    not empty __init__ or property stubs."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except OSError:
        return errors

    def _is_ellipsis_body(body: list[ast.stmt]) -> bool:
        if len(body) == 1 and isinstance(body[0], ast.Expr):
            val = body[0].value
            if isinstance(val, ast.Constant) and val.value is Ellipsis:
                return True
        elif len(body) == 1 and isinstance(body[0], ast.Pass):
            return True
        return False

    def _is_dataclass(class_def: ast.ClassDef) -> bool:
        for dec in class_def.decorator_list:
            if isinstance(dec, ast.Name) and dec.id == "dataclass":
                return True
            if isinstance(dec, ast.Call):
                func = dec.func
                if isinstance(func, ast.Name) and func.id == "dataclass":
                    return True
                if isinstance(func, ast.Attribute) and func.attr == "dataclass":
                    return True
            if isinstance(dec, ast.Attribute) and dec.attr == "dataclass":
                return True
        return False

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and _is_dataclass(node):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if item.name == "__init__" and _is_ellipsis_body(item.body):
                        errors.append(
                            f"{file_path}:{item.lineno}: error: dataclass '{node.name}' must declare fields as class attributes, "
                            f"not stub '__init__' methods"
                        )
                    for dec in item.decorator_list:
                        if (
                            isinstance(dec, ast.Name)
                            and dec.id == "property"
                            and _is_ellipsis_body(item.body)
                        ):
                            errors.append(
                                f"{file_path}:{item.lineno}: error: dataclass '{node.name}' must declare fields as class attributes, "
                                f"not stub '@property' methods"
                            )
    return errors


def check_no_frozen_exceptions(file_path: str) -> list[str]:
    """Check that exception classes are not decorated with @dataclass(frozen=True)."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except (OSError, SyntaxError):
        return errors

    def _inherits_exception(class_def: ast.ClassDef) -> bool:
        for base in class_def.bases:
            if isinstance(base, ast.Name) and (
                base.id.endswith("Error")
                or base.id.endswith("Exception")
                or base.id in ("Exception", "BaseException")
            ):
                return True
            if isinstance(base, ast.Attribute) and (
                base.attr.endswith("Error")
                or base.attr.endswith("Exception")
                or base.attr in ("Exception", "BaseException")
            ):
                return True
        return False

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and _inherits_exception(node):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call):
                    func = dec.func
                    is_dc = (isinstance(func, ast.Name) and func.id == "dataclass") or (
                        isinstance(func, ast.Attribute) and func.attr == "dataclass"
                    )
                    if is_dc:
                        for kw in dec.keywords:
                            if (
                                kw.arg == "frozen"
                                and isinstance(kw.value, ast.Constant)
                                and kw.value.value is True
                            ):
                                errors.append(
                                    f"{file_path}:{node.lineno}: error: Exception class '{node.name}' cannot be a frozen dataclass (@dataclass(frozen=True)) "
                                    f"because Python assigns __traceback__ on exception instances during execution."
                                )
    return errors


def check_no_stubs(file_path: str) -> list[str]:
    """Check that library modules do not contain unfinished implementation stubs.

    Rejects:
      - 'raise NotImplementedError' in any method or function of concrete implementation classes
        (and all methods/functions in '_impl.py' files).
      - '...' (Ellipsis) as a method or function body in concrete implementation classes (non-Protocol classes).
      - '# TODO_' markers or '# TODO' comments in implementation modules.
    """
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
        tree = ast.parse(content, filename=file_path)
    except (OSError, SyntaxError):
        return errors

    is_impl = file_path.endswith("_impl.py")

    # Check for TODO stub comments in implementation modules
    if is_impl:
        import io

        try:
            tokens = tokenize.tokenize(io.BytesIO(content.encode("utf-8")).readline)
            for tok in tokens:
                if tok.type == tokenize.COMMENT:
                    comment_text = tok.string
                    if "TODO_" in comment_text or re.search(
                        r"#\s*TODO\b", comment_text, re.IGNORECASE
                    ):
                        errors.append(
                            f"{file_path}:{tok.start[0]}: error: unfinished stub comment found: '{comment_text.strip()}'"
                        )
        except (tokenize.TokenError, IndentationError):
            pass

    def _is_protocol(cls_node: ast.ClassDef) -> bool:
        for b in cls_node.bases:
            if isinstance(b, ast.Name) and b.id == "Protocol":
                return True
            if isinstance(b, ast.Attribute) and b.attr == "Protocol":
                return True
        return False

    def _is_ellipsis_body(body: list[ast.stmt]) -> bool:
        stmts = [
            s
            for s in body
            if not (
                isinstance(s, ast.Expr)
                and isinstance(s.value, ast.Constant)
                and isinstance(s.value.value, str)
            )
        ]
        if len(stmts) == 1 and isinstance(stmts[0], ast.Expr):
            val = stmts[0].value
            if isinstance(val, ast.Constant) and val.value is Ellipsis:
                return True
        return False

    def _find_not_implemented_raise(body: list[ast.stmt]) -> Optional[int]:
        for s in body:
            for node in ast.walk(s):
                if isinstance(node, ast.Raise):
                    exc = node.exc
                    if exc is None:
                        continue
                    if isinstance(exc, ast.Name) and exc.id == "NotImplementedError":
                        return node.lineno
                    if isinstance(exc, ast.Call):
                        func = exc.func
                        if (
                            isinstance(func, ast.Name)
                            and func.id == "NotImplementedError"
                        ):
                            return node.lineno
                        if (
                            isinstance(func, ast.Attribute)
                            and func.attr == "NotImplementedError"
                        ):
                            return node.lineno
        return None

    # Check top-level functions in implementation modules
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == "__initialize__":
                continue
            if is_impl:
                if _is_ellipsis_body(node.body):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: function '{node.name}' contains stub '...'; concrete implementation required"
                    )
                raise_line = _find_not_implemented_raise(node.body)
                if raise_line is not None:
                    errors.append(
                        f"{file_path}:{raise_line}: error: function '{node.name}' contains stub 'raise NotImplementedError'; concrete implementation required"
                    )

    # Check class methods
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            is_proto = _is_protocol(node)
            # In an _impl.py module, or for any non-Protocol class in a library module:
            if is_impl or not is_proto:
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if _is_ellipsis_body(item.body):
                            errors.append(
                                f"{file_path}:{item.lineno}: error: method '{item.name}' contains stub '...'; concrete implementation required"
                            )
                        raise_line = _find_not_implemented_raise(item.body)
                        if raise_line is not None:
                            errors.append(
                                f"{file_path}:{raise_line}: error: method '{item.name}' contains stub 'raise NotImplementedError'; concrete implementation required"
                            )

    return errors


_BANNED_PRAGMA_BROAD_EXCEPTION = re.compile(
    r"#\s*(?:cleanroom:\s*(?:allow-broad-exception|allow-exception-eating)|intentional-catch|allow-broad-exception)\b",
    re.IGNORECASE,
)


def check_no_broad_exception_pragma(file_path: str) -> list[str]:
    """Check that library modules do not use '# cleanroom: allow-broad-exception' or related pragmas.
    Pragma escape hatches for broad exceptions are strictly prohibited in library code."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, "rb") as f:
            for tok in tokenize.tokenize(f.readline):
                if tok.type == tokenize.COMMENT:
                    if _BANNED_PRAGMA_BROAD_EXCEPTION.search(tok.string):
                        errors.append(
                            f"{file_path}:{tok.start[0]}: error: '{tok.string.strip()}' is prohibited; "
                            f"broad exception pragmas are not allowed in library code"
                        )
    except (tokenize.TokenError, OSError, SyntaxError):
        pass
    return errors


def _is_handler_reified(
    h: ast.ExceptHandler, enclosing_scope: Optional[ast.AST] = None
) -> bool:
    """Determine whether the caught exception variable is legitimately reified,
    stored into a result structure/attribute, passed to a failure handler,
    or returned/yielded, rather than silently suppressed."""
    if not h.name:
        return False
    exc_name = h.name
    tracked_names = {exc_name}

    def _references_tracked(node: ast.AST) -> bool:
        for child in ast.walk(node):
            if (
                isinstance(child, ast.Name)
                and child.id in tracked_names
                and isinstance(child.ctx, ast.Load)
            ):
                return True
        return False

    def _is_call_reification(call: ast.Call) -> bool:
        # Pure queries and built-in conversion/print functions are not failure handlers or collectors
        if isinstance(call.func, ast.Name) and call.func.id in {
            "print",
            "str",
            "repr",
            "type",
            "isinstance",
            "issubclass",
            "id",
            "bool",
            "len",
        }:
            return False
        for arg in call.args:
            if _references_tracked(arg):
                return True
        for kw in call.keywords:
            if _references_tracked(kw.value):
                return True
        return False

    # Propagate tracked aliases across local assignments within the handler body
    for stmt in ast.walk(h):
        if isinstance(stmt, ast.Assign):
            for t in stmt.targets:
                if (
                    isinstance(t, ast.Name)
                    and stmt.value
                    and _references_tracked(stmt.value)
                ):
                    tracked_names.add(t.id)

    # Walk handler body to check for structured capture
    for stmt in ast.walk(h):
        # 1. Attribute or Subscript assignment (e.g. _result.error = exc, results[node] = exc)
        if isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            for t in targets:
                if isinstance(t, (ast.Attribute, ast.Subscript)):
                    if stmt.value and _references_tracked(stmt.value):
                        return True
        # 2. Call argument (e.g. record_failure(exc), NodeResult(..., error=exc), errors.append(exc))
        if isinstance(stmt, ast.Call):
            if _is_call_reification(stmt):
                return True
        # 3. Return or Yield (e.g. return NodeResult(error=exc), return False, exc)
        if isinstance(stmt, (ast.Return, ast.Yield, ast.YieldFrom)):
            if stmt.value and _references_tracked(stmt.value):
                return True

    # If the handler assigned the caught exception to a local variable (tracked_names),
    # verify if the enclosing function or loop scope reifies that variable into a call, return, or attribute.
    if enclosing_scope is not None and len(tracked_names) > 1:
        for stmt in ast.walk(enclosing_scope):
            if stmt is h:
                continue
            if isinstance(stmt, (ast.Return, ast.Yield, ast.YieldFrom)):
                if stmt.value and _references_tracked(stmt.value):
                    return True
            elif isinstance(stmt, ast.Call):
                if _is_call_reification(stmt):
                    return True
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                for t in targets:
                    if isinstance(t, (ast.Attribute, ast.Subscript)):
                        if stmt.value and _references_tracked(stmt.value):
                            return True
            elif isinstance(stmt, ast.Raise):
                if stmt.exc and _references_tracked(stmt.exc):
                    return True

    return False


def check_exception_eating(file_path: str) -> list[str]:
    """Check that library modules do not suppress unexpected failures by catching
    broad exceptions (bare except, Exception, BaseException) without re-raising or
    reifying into an error/result structure or failure handler."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            source = f.read()
            tree = ast.parse(source, filename=file_path)
    except (OSError, SyntaxError):
        return errors

    parent_map: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parent_map[child] = parent

    for node in ast.walk(tree):
        if isinstance(node, (ast.Try, ast.TryStar)):
            enclosing_scope: Optional[ast.AST] = None
            curr = parent_map.get(node)
            while curr is not None:
                if isinstance(curr, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
                    enclosing_scope = curr
                    break
                curr = parent_map.get(curr)

            for h in node.handlers:
                is_broad = False
                if h.type is None:
                    is_broad = True
                elif isinstance(h.type, ast.Name) and h.type.id in (
                    "Exception",
                    "BaseException",
                ):
                    is_broad = True
                elif isinstance(h.type, ast.Tuple):
                    for elt in h.type.elts:
                        if isinstance(elt, ast.Name) and elt.id in (
                            "Exception",
                            "BaseException",
                        ):
                            is_broad = True
                if is_broad:
                    has_raise = any(isinstance(stmt, ast.Raise) for stmt in ast.walk(h))
                    if has_raise:
                        continue

                    if _is_handler_reified(h, enclosing_scope):
                        continue

                    type_str = ast.unparse(h.type) if h.type else "bare except"
                    errors.append(
                        f"{file_path}:{h.lineno}: error: broad exception eating detected: '{type_str}' "
                        f"must not suppress unexpected failures; re-raise or allow exceptions to propagate"
                    )
    return errors


def check_type_ignore(file_path: str) -> list[str]:
    """Check that library modules do not use '# type: ignore' comments.
    Type checker errors must be resolved through proper declarations rather than suppressed."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, "rb") as f:
            for tok in tokenize.tokenize(f.readline):
                if tok.type == tokenize.COMMENT:
                    if re.search(r"#\s*(?:type|pyright):\s*ignore\b", tok.string):
                        errors.append(
                            f"{file_path}:{tok.start[0]}: error: '# type: ignore' is prohibited; "
                            f"type errors must be properly resolved rather than suppressed"
                        )
    except (tokenize.TokenError, OSError, SyntaxError):
        pass
    return errors


def check_no_pragma_no_cover(file_path: str) -> list[str]:
    """Check that modules do not use '# pragma: no cover' or '# no cover' comments.
    Coverage exclusions must use 'with unreachable:' or 'unreachable()' only when instructed by coverage."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, "rb") as f:
            for tok in tokenize.tokenize(f.readline):
                if tok.type == tokenize.COMMENT:
                    if re.search(r"#\s*(?:pragma:\s*no\s*cover|no\s*cover)\b", tok.string):
                        errors.append(
                            f"{file_path}:{tok.start[0]}: error: '# pragma: no cover' is prohibited; "
                            f"use 'with unreachable:' or 'unreachable()' instead (only when instructed by coverage)"
                        )
    except (tokenize.TokenError, OSError, SyntaxError):
        pass
    return errors


def check_test_impl_imports(lib_pkg: str, file_path: str) -> list[str]:
    """Check that a test module (<target>_test.py) only imports from its target module (<target>)
    and does not import any other implementation module (*_impl.py) or foreign Impl class."""
    errors: list[str] = []
    base = os.path.basename(file_path)
    if not base.endswith("_test.py"):
        return errors
    target_stem = base[:-8]
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except OSError:
        return errors

    target_imported = False
    module_imported = False
    imported_target_classes: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod_name = alias.name.split(".")[-1]
                if mod_name.endswith("_impl") and mod_name != target_stem:
                    errors.append(
                        f"{file_path}:{node.lineno}: error: test module must only import target implementation module '{target_stem}', but imports '{alias.name}'"
                    )
                elif alias.name.endswith("Impl"):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: implementation classes do not use an 'Impl' suffix; import '{alias.name[:-4]}' instead of '{alias.name}'"
                    )
                if mod_name == target_stem:
                    target_imported = True
                    module_imported = True
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mod_parts = node.module.split(".")
                for p in mod_parts:
                    if p.endswith("_impl") and p != target_stem:
                        errors.append(
                            f"{file_path}:{node.lineno}: error: test module must only import target implementation module '{target_stem}', but imports from '{node.module}'"
                        )
                        break
                if node.module in (
                    f"lib.{target_stem}",
                    target_stem,
                ) or node.module.endswith(f".{target_stem}"):
                    target_imported = True
                    for alias in node.names:
                        imported_target_classes.add(alias.name)
            for alias in node.names:
                if alias.name.endswith("_impl") and alias.name != target_stem:
                    errors.append(
                        f"{file_path}:{node.lineno}: error: test module must only import target implementation module '{target_stem}', but imports '{alias.name}'"
                    )
                if alias.name == target_stem:
                    target_imported = True
                    module_imported = True
                if alias.name.endswith("Impl") and (
                    not node.module
                    or node.module.split(".")[-1].endswith("_impl")
                    or node.module.split(".")[-1] == target_stem
                ):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: implementation classes do not use an 'Impl' suffix; import '{alias.name[:-4]}' instead of '{alias.name}'"
                    )
        elif isinstance(node, ast.Call):
            func = node.func
            is_import_call = False
            if isinstance(func, ast.Name) and func.id == "__import__":
                is_import_call = True
            elif (
                isinstance(func, ast.Attribute)
                and func.attr == "import_module"
                and isinstance(func.value, ast.Name)
                and func.value.id == "importlib"
            ):
                is_import_call = True
            if is_import_call and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                    for p in arg0.value.split("."):
                        if p.endswith("_impl") and p != target_stem:
                            errors.append(
                                f"{file_path}:{node.lineno}: error: test module must only import target implementation module '{target_stem}', but dynamically imports '{arg0.value}'"
                            )

    if module_imported:
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == target_stem
            ):
                imported_target_classes.add(node.attr)

    impl_py = os.path.join(lib_pkg, target_stem + ".py")
    if target_stem.endswith("_impl") and os.path.isfile(impl_py):
        impl_classes: set[str] = set()
        try:
            with open(impl_py, encoding="utf-8") as f:
                impl_tree = ast.parse(f.read(), filename=impl_py)
            for node in impl_tree.body:
                if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                    impl_classes.add(node.name)
        except (OSError, SyntaxError):
            pass

        if not target_imported:
            pkg_prefix = (
                f"{lib_pkg.replace('/', '.')}.{target_stem}"
                if "/" in lib_pkg
                else f"lib.{target_stem}"
            )
            errors.append(
                f"{file_path}: error: test module must import target implementation module '{pkg_prefix}'"
            )
        elif impl_classes and not (imported_target_classes & impl_classes):
            has_impl_suffix_match = any(
                f"{c}Impl" in imported_target_classes for c in impl_classes
            )
            if not has_impl_suffix_match:
                expected_str = ", ".join(sorted(impl_classes))
                errors.append(
                    f"{file_path}: error: test module must import target class ({expected_str}) from target implementation module '{target_stem}'"
                )

    return errors


ALLOW_PRIVATE_IMPORT_RE = re.compile(
    r"#\s*(?:cleanroom:\s*allow-private-import|allow-private-import)\b"
)


def check_no_private_imports(
    file_path: str, tree: Optional[ast.AST] = None
) -> list[str]:
    """Check that a test or pretense module does not import private symbols (_*) from library modules."""
    errors: list[str] = []
    if not os.path.exists(file_path) and tree is None:
        return errors

    lines: list[str] = []
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            pass

    if tree is None:
        try:
            content = "\n".join(lines)
            tree = ast.parse(content, filename=file_path)
        except (SyntaxError, OSError):
            return errors

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            lineno = getattr(node, "lineno", 1)
            line_has_pragma = False
            for check_idx in (lineno - 1, lineno - 2):
                if 0 <= check_idx < len(lines):
                    if ALLOW_PRIVATE_IMPORT_RE.search(lines[check_idx]):
                        line_has_pragma = True
                        break
            if line_has_pragma:
                continue

            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod.startswith(
                    ("typing", "dataclasses", "unittest", "hypothesis", "__future__")
                ):
                    continue
                for alias in node.names:
                    name = alias.name
                    if name.startswith("_") and name not in (
                        "__initialize__",
                        "_initialize_",
                        "__future__",
                    ):
                        errors.append(
                            f"{file_path}:{lineno}: error: prohibited private import '{name}' from '{mod}'. "
                            f"Tests must only import public specification symbols and lifecycle hooks."
                        )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    name = alias.name.split(".")[-1]
                    if name.startswith("_") and name not in (
                        "__initialize__",
                        "_initialize_",
                    ):
                        errors.append(
                            f"{file_path}:{lineno}: error: prohibited private module/symbol import '{alias.name}'. "
                            f"Tests must only import public specification symbols."
                        )
    return errors


def check_no_bare_parts_imports(
    file_path: str, tree: Optional[ast.AST] = None
) -> list[str]:
    """Ensures test and pretense modules do not use bare un-scoped 'parts.' imports."""
    errors: list[str] = []
    if not os.path.exists(file_path) and tree is None:
        return errors

    if tree is None:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=file_path)
        except (SyntaxError, OSError):
            return errors

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "parts" or node.module.startswith("parts."):
                lineno = getattr(node, "lineno", 1)
                errors.append(
                    f"{file_path}:{lineno}: error: prohibited bare 'parts.' import '{node.module}'. "
                    f"Cleanroom modules must use package-qualified imports prefixed by the "
                    f"scope name (e.g. 'from <scope>.parts.<unit>...'), not bare 'parts.'."
                )
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "parts" or alias.name.startswith("parts."):
                    lineno = getattr(node, "lineno", 1)
                    errors.append(
                        f"{file_path}:{lineno}: error: prohibited bare 'parts.' import '{alias.name}'. "
                        f"Cleanroom modules must use package-qualified imports prefixed by the "
                        f"scope name (e.g. 'import <scope>.parts.<unit>...'), not bare 'parts.'."
                    )
    return errors


def check_no_relative_parent_imports(
    file_path: str, tree: Optional[ast.AST] = None
) -> list[str]:
    """Ensures test and pretense modules do not use multi-dot relative parent imports ('..')."""
    errors: list[str] = []
    if not os.path.exists(file_path) and tree is None:
        return errors

    if tree is None:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=file_path)
        except (SyntaxError, OSError):
            return errors

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level and node.level > 1:
            lineno = getattr(node, "lineno", 1)
            dots = "." * node.level
            mod_suffix = node.module or ""
            full_mod = f"{dots}{mod_suffix}"
            errors.append(
                f"{file_path}:{lineno}: error: prohibited relative parent import '{full_mod}'. "
                f"Cleanroom modules must use package-qualified imports prefixed by the "
                f"scope name (e.g. 'from <scope>.parts.<unit>...'), not relative parent imports."
            )
    return errors


ALLOW_TAUTOLOGY_RE = re.compile(
    r"#\s*(?:cleanroom:\s*allow-tautology|allow-tautology)\b"
)
ALLOW_SYS_MODULES_RE = re.compile(
    r"#\s*(?:cleanroom:\s*allow-sys-modules|allow-sys-modules)\b"
)


def check_tautological_assertions(
    file_path: str, tree: Optional[ast.AST] = None, check_empty: bool = False
) -> list[str]:
    """Check that test methods do not contain tautological assertions or (optionally) empty bodies."""
    errors: list[str] = []
    if not os.path.exists(file_path) and tree is None:
        return errors

    lines: list[str] = []
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            pass

    if tree is None:
        try:
            content = "\n".join(lines)
            tree = ast.parse(content, filename=file_path)
        except (SyntaxError, OSError):
            return errors

    for node in ast.walk(tree):
        if check_empty and isinstance(node, ast.ClassDef):
            is_test_class = node.name.startswith("Test") or any(
                (isinstance(b, ast.Name) and "TestCase" in b.id)
                or (isinstance(b, ast.Attribute) and b.attr == "TestCase")
                for b in node.bases
            )
            if not is_test_class:
                continue
            for item in node.body:
                if isinstance(
                    item, (ast.FunctionDef, ast.AsyncFunctionDef)
                ) and item.name.startswith("test_"):
                    is_skipped = any(
                        "skip" in ast.unparse(d).lower() for d in item.decorator_list
                    )
                    if not is_skipped:
                        real_stmts = [
                            s
                            for s in item.body
                            if not (
                                isinstance(s, ast.Expr)
                                and isinstance(s.value, ast.Constant)
                                and isinstance(s.value.value, str)
                            )
                        ]
                        if not real_stmts or all(
                            (isinstance(s, ast.Pass))
                            or (
                                isinstance(s, ast.Expr)
                                and getattr(s, "value", None)
                                and isinstance(getattr(s, "value"), ast.Constant)
                                and getattr(s, "value").value is ...
                            )
                            for s in real_stmts
                        ):
                            errors.append(
                                f"{file_path}:{item.lineno}: error: empty test method '{item.name}'; tests must perform assertions."
                            )

        elif isinstance(node, ast.Call):
            lineno = getattr(node, "lineno", 1)
            line_has_pragma = any(
                0 <= check_idx < len(lines)
                and ALLOW_TAUTOLOGY_RE.search(lines[check_idx])
                for check_idx in (lineno - 1, lineno - 2)
            )
            if line_has_pragma:
                continue
            fn_name = ""
            if isinstance(node.func, ast.Attribute):
                fn_name = node.func.attr
            elif isinstance(node.func, ast.Name):
                fn_name = node.func.id

            if fn_name in ("assertTrue", "assert_true") and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and bool(arg.value) is True:
                    errors.append(
                        f"{file_path}:{lineno}: error: tautological assertion '{fn_name}({arg.value!r})'; tests must assert on actual behavior."
                    )
            elif fn_name in ("assertFalse", "assert_false") and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and bool(arg.value) is False:
                    errors.append(
                        f"{file_path}:{lineno}: error: tautological assertion '{fn_name}({arg.value!r})'; tests must assert on actual behavior."
                    )
            elif (
                fn_name in ("assertEqual", "assert_equal", "assertIs", "assert_is")
                and len(node.args) >= 2
            ):
                arg1, arg2 = node.args[0], node.args[1]
                if (
                    isinstance(arg1, ast.Constant)
                    and isinstance(arg2, ast.Constant)
                    and arg1.value == arg2.value
                ):
                    errors.append(
                        f"{file_path}:{lineno}: error: tautological assertion '{fn_name}({arg1.value!r}, {arg2.value!r})'; tests must assert on actual behavior."
                    )

        elif isinstance(node, ast.Assert):
            lineno = getattr(node, "lineno", 1)
            line_has_pragma = any(
                0 <= check_idx < len(lines)
                and ALLOW_TAUTOLOGY_RE.search(lines[check_idx])
                for check_idx in (lineno - 1, lineno - 2)
            )
            if line_has_pragma:
                continue
            if isinstance(node.test, ast.Constant) and bool(node.test.value) is True:
                errors.append(
                    f"{file_path}:{lineno}: error: tautological assertion 'assert {node.test.value!r}'; tests must assert on actual behavior."
                )

    return errors


ALLOW_ERROR_TEST_RE = re.compile(
    r"#\s*(?:cleanroom:\s*allow-error-test|pragma:\s*allow-error-test|allow-error-test)\b"
)


def _find_contracted_spec_errors(file_path: str) -> set[str]:
    """Extracts exception names declared in companion low/*.pyi specifications."""
    declared: set[str] = set()
    if not file_path or not os.path.exists(file_path):
        return declared

    dir_path = os.path.abspath(os.path.dirname(file_path))
    low_dirs: list[str] = []
    curr = dir_path
    for _ in range(5):
        cand = os.path.join(curr, "low")
        if os.path.isdir(cand) and cand not in low_dirs:
            low_dirs.append(cand)
        cand_parent_low = os.path.join(curr, "..", "low")
        if os.path.isdir(cand_parent_low):
            cand_norm = os.path.abspath(cand_parent_low)
            if cand_norm not in low_dirs:
                low_dirs.append(cand_norm)
        parent = os.path.dirname(curr)
        if not parent or parent == curr:
            break
        curr = parent

    for ld in low_dirs:
        try:
            files = os.listdir(ld)
        except OSError:
            continue
        for f in files:
            if f.endswith(".pyi"):
                p = os.path.join(ld, f)
                try:
                    with open(p, "r", encoding="utf-8") as pyi_file:
                        pyi_content = pyi_file.read()
                        tree = ast.parse(pyi_content, filename=p)
                    for node in ast.walk(tree):
                        if isinstance(node, ast.ClassDef):
                            is_exc = node.name.endswith("Error") or node.name.endswith(
                                "Exception"
                            )
                            for b in node.bases:
                                b_id = getattr(b, "id", "") or getattr(b, "attr", "")
                                if "Exception" in b_id or "Error" in b_id:
                                    is_exc = True
                            if is_exc:
                                declared.add(node.name)
                        elif (
                            isinstance(node, ast.FunctionDef)
                            and ast.get_docstring(node)
                        ) or (isinstance(node, ast.Module) and ast.get_docstring(node)):
                            doc = ast.get_docstring(node) or ""
                            if "Raises:" in doc or "raises:" in doc:
                                for line in doc.splitlines():
                                    parts = line.strip().split(":")
                                    if parts and parts[0].endswith("Error"):
                                        declared.add(parts[0].strip())
                except (SyntaxError, OSError):
                    pass

    return declared


def check_no_error_testing(file_path: str, tree: Optional[ast.AST] = None) -> list[str]:
    """Check that test methods do not assert or catch contract violation errors (*Error)."""
    errors: list[str] = []
    if not os.path.exists(file_path) and tree is None:
        return errors

    lines: list[str] = []
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            pass

    if tree is None:
        try:
            content = "\n".join(lines)
            tree = ast.parse(content, filename=file_path)
        except (SyntaxError, OSError):
            return errors

    contracted_errors = _find_contracted_spec_errors(file_path)

    def _extract_error_names(expr: ast.AST) -> list[str]:
        names: list[str] = []
        if isinstance(expr, ast.Name) and expr.id.endswith("Error"):
            names.append(expr.id)
        elif isinstance(expr, ast.Attribute) and expr.attr.endswith("Error"):
            names.append(expr.attr)
        elif isinstance(expr, ast.Tuple):
            for elt in expr.elts:
                names.extend(_extract_error_names(elt))
        return names

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue

        call_node = node
        lineno = getattr(call_node, "lineno", 1)
        line_has_pragma = any(
            0 <= check_idx < len(lines) and ALLOW_ERROR_TEST_RE.search(lines[check_idx])
            for check_idx in (lineno - 1, lineno - 2)
        )
        if line_has_pragma:
            continue

        fn_name = ""
        if isinstance(call_node.func, ast.Attribute):
            fn_name = call_node.func.attr
        elif isinstance(call_node.func, ast.Name):
            fn_name = call_node.func.id

        if (
            fn_name in ("assertRaises", "assert_raises", "raises", "violating")
            and call_node.args
        ):
            err_names = _extract_error_names(call_node.args[0])
            for err_name in err_names:
                if err_name in contracted_errors:
                    continue
                errors.append(
                    f"{file_path}:{lineno}: error [NO_ERROR_TESTING]: Contract violation errors (*Error) designate checked preconditions that callers must satisfy and cannot be tested (found '{err_name}'). Preconditions cannot be tested, even if explicitly checked in code. Tests and transitions must never assert or expect *Error exceptions; preconditions must be satisfied by the caller (or gated via require(...) in Pretense)."
                )

    return errors


ALLOW_TRY_EXCEPT_RE = re.compile(
    r"#\s*(?:cleanroom:\s*allow-try-except|pragma:\s*allow-try-except|allow-try-except)\b"
)


def check_no_try_except_in_tests(
    file_path: str, tree: Optional[ast.AST] = None
) -> list[str]:
    """Check that test methods and scenarios do not use try/except blocks.

    Exception testing must use 'with self.assertRaises(...):' or 'with pytest.raises(...):'
    for fail-closed assertion semantics.
    """
    errors: list[str] = []
    if not os.path.exists(file_path) and tree is None:
        return errors

    lines: list[str] = []
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            pass

    if tree is None:
        try:
            content = "\n".join(lines)
            tree = ast.parse(content, filename=file_path)
        except (SyntaxError, OSError):
            return errors

    test_methods: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            is_test_class = any(
                "TestCase" in (getattr(b, "id", "") or getattr(b, "attr", ""))
                or "Test" in (getattr(b, "id", "") or getattr(b, "attr", ""))
                or node.name.endswith("Test")
                or node.name.startswith("Test")
                for b in node.bases
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if item.name in (
                        "setUp",
                        "tearDown",
                        "setUpClass",
                        "tearDownClass",
                    ):
                        continue
                    if is_test_class or item.name.startswith("test_"):
                        test_methods.add(id(item))

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            is_test_func = (
                id(node) in test_methods
                or node.name.startswith("test_")
                or any(
                    (isinstance(dec, ast.Name) and dec.id in ("scenario", "transition"))
                    or (
                        isinstance(dec, ast.Call)
                        and getattr(dec.func, "id", "") in ("scenario", "transition")
                    )
                    or (
                        isinstance(dec, ast.Call)
                        and getattr(getattr(dec.func, "value", None), "id", "")
                        == "transition"
                    )
                    for dec in node.decorator_list
                )
                or any(
                    term in node.name.lower()
                    for term in (
                        "raise",
                        "error",
                        "reject",
                        "failure",
                        "fail",
                        "except",
                    )
                )
            )
            if not is_test_func:
                continue
            for inner in ast.walk(node):
                if isinstance(inner, ast.Try) and inner.handlers:
                    lineno = getattr(inner, "lineno", 1)
                    line_has_pragma = any(
                        0 <= check_idx < len(lines)
                        and ALLOW_TRY_EXCEPT_RE.search(lines[check_idx])
                        for check_idx in (lineno - 1, lineno - 2)
                    )
                    if line_has_pragma:
                        continue
                    errors.append(
                        f"{file_path}:{lineno}: error [NO_TRY_EXCEPT_IN_TESTS]: Test method '{node.name}' uses a try/except block. Testing expected exceptions must use 'with self.assertRaises(ContractedError):' or 'with pytest.raises(ContractedError):' to ensure fail-closed test execution; catching exceptions directly in test methods is prohibited."
                    )

    return errors


def check_no_sys_modules_tampering(
    file_path: str, tree: Optional[ast.AST] = None
) -> list[str]:
    """Check that test modules do not mutate or delete from sys.modules."""
    errors: list[str] = []
    if not os.path.exists(file_path) and tree is None:
        return errors

    lines: list[str] = []
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            pass

    if tree is None:
        try:
            content = "\n".join(lines)
            tree = ast.parse(content, filename=file_path)
        except (SyntaxError, OSError):
            return errors

    def is_sys_modules(node: ast.AST) -> bool:
        if isinstance(node, ast.Attribute) and node.attr == "modules":
            if isinstance(node.value, ast.Name) and node.value.id == "sys":
                return True
        return False

    for node in ast.walk(tree):
        lineno = getattr(node, "lineno", 1)
        line_has_pragma = any(
            0 <= check_idx < len(lines)
            and ALLOW_SYS_MODULES_RE.search(lines[check_idx])
            for check_idx in (lineno - 1, lineno - 2)
        )
        if line_has_pragma:
            continue

        if isinstance(node, ast.Delete):
            for target in node.targets:
                if isinstance(target, ast.Subscript) and is_sys_modules(target.value):
                    errors.append(
                        f"{file_path}:{lineno}: error: prohibited sys.modules mutation in test module. "
                        f"Module unloading/deletion corrupts Python runtime and dataclass caches."
                    )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and node.func.attr in (
                "pop",
                "clear",
            ):
                if is_sys_modules(node.func.value):
                    errors.append(
                        f"{file_path}:{lineno}: error: prohibited sys.modules.{node.func.attr}() call in test module. "
                        f"Module unloading/deletion corrupts Python runtime and dataclass caches."
                    )
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Subscript) and is_sys_modules(target.value):
                    errors.append(
                        f"{file_path}:{lineno}: error: prohibited direct assignment to sys.modules[...] in test module."
                    )
    return errors


ALLOW_LIFECYCLE_SCOPE_LEAK_RE = re.compile(
    r"#\s*(?:cleanroom:\s*allow-lifecycle-scope-leak|pragma:\s*allow-lifecycle-scope-leak|allow-lifecycle-scope-leak)\b"
)


def check_no_lifecycle_scope_leaks(
    file_path: str, tree: Optional[ast.AST] = None
) -> list[str]:
    """Check that test modules do not leak lifecycle phase scopes or open ephemeral phases.

    Specifically enforces:
    1. No returning from inside 'with enter_phase(...)', which closes the phase context upon return.
    2. No test helper methods opening ephemeral 'with enter_phase(...)', which destroy instantiated
       singletons as soon as the helper returns.
    """
    errors: list[str] = []
    if not os.path.exists(file_path) and tree is None:
        return errors

    lines: list[str] = []
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            pass

    if tree is None:
        try:
            content = "\n".join(lines)
            tree = ast.parse(content, filename=file_path)
        except (SyntaxError, OSError):
            return errors

    def _has_pragma(lineno: int) -> bool:
        return any(
            0 <= check_idx < len(lines)
            and ALLOW_LIFECYCLE_SCOPE_LEAK_RE.search(lines[check_idx])
            for check_idx in (lineno - 1, lineno - 2)
        )

    def _is_enter_phase_call(expr: ast.AST) -> bool:
        if isinstance(expr, ast.Call):
            func = expr.func
            if isinstance(func, ast.Name) and func.id == "enter_phase":
                return True
            if isinstance(func, ast.Attribute) and func.attr == "enter_phase":
                return True
        elif isinstance(expr, ast.Name) and expr.id == "enter_phase":
            return True
        elif isinstance(expr, ast.Attribute) and expr.attr == "enter_phase":
            return True
        return False

    def _with_has_enter_phase(with_node: ast.AST) -> bool:
        if not isinstance(with_node, (ast.With, ast.AsyncWith)):
            return False
        for item in with_node.items:
            if _is_enter_phase_call(item.context_expr):
                return True
        return False

    def _find_returns_in_body(body: list[ast.stmt]) -> list[ast.Return]:
        returns: list[ast.Return] = []
        stack: list[ast.AST] = list(body)
        while stack:
            curr = stack.pop()
            if isinstance(
                curr, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
            ):
                continue
            if isinstance(curr, ast.Return):
                returns.append(curr)
            for child in ast.iter_child_nodes(curr):
                stack.append(child)
        return returns

    # 1. Check for return statements inside 'with enter_phase(...)'
    for node in ast.walk(tree):
        if _with_has_enter_phase(node):
            with_lineno = getattr(node, "lineno", 1)
            returns = _find_returns_in_body(getattr(node, "body", []))
            for ret_node in returns:
                ret_lineno = getattr(ret_node, "lineno", 1)
                if not (_has_pragma(ret_lineno) or _has_pragma(with_lineno)):
                    errors.append(
                        f"{file_path}:{ret_lineno}: error [LIFECYCLE_SCOPE_LEAK]: "
                        f"Returning from inside 'with enter_phase(...)' closes the phase scope upon return, "
                        f"causing singletons or context state to leak or be destroyed outside the active scope. "
                        f"Enclose the test method or setup in 'enter_phase' instead of returning from within an ephemeral phase block."
                    )

    # 2. Check for test helper methods/functions opening ephemeral 'with enter_phase(...)'
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_node = node
            fn_lineno = getattr(fn_node, "lineno", 1)
            is_test_func = (
                fn_node.name.startswith("test_")
                or fn_node.name
                in (
                    "setUp",
                    "tearDown",
                    "setUpClass",
                    "tearDownClass",
                    "setUpModule",
                    "tearDownModule",
                )
                or any(
                    (isinstance(dec, ast.Name) and dec.id in ("scenario", "transition"))
                    or (
                        isinstance(dec, ast.Call)
                        and getattr(dec.func, "id", "") in ("scenario", "transition")
                    )
                    or (
                        isinstance(dec, ast.Call)
                        and getattr(getattr(dec.func, "value", None), "id", "")
                        == "transition"
                    )
                    for dec in fn_node.decorator_list
                )
            )
            is_context_mgr = any(
                "contextmanager"
                in (
                    getattr(dec, "id", "")
                    or getattr(getattr(dec, "value", None), "id", "")
                    or getattr(dec, "attr", "")
                )
                for dec in fn_node.decorator_list
            ) or any(
                isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(fn_node)
            )

            if not is_test_func and not is_context_mgr:
                stack: list[ast.AST] = list(fn_node.body)
                while stack:
                    curr = stack.pop()
                    if isinstance(
                        curr, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                    ):
                        continue
                    if _with_has_enter_phase(curr):
                        with_lineno = getattr(curr, "lineno", 1)
                        if not (_has_pragma(with_lineno) or _has_pragma(fn_lineno)):
                            errors.append(
                                f"{file_path}:{with_lineno}: error [LIFECYCLE_SCOPE_LEAK]: "
                                f"Test helper '{fn_node.name}' opens an ephemeral 'with enter_phase(...)'. "
                                f"Singletons instantiated or mutated within ephemeral scopes are destroyed or detached when the helper returns. "
                                f"Test methods must execute setup, operations, and assertions within an active phase scope opened in 'setUp'/'tearDown' or wrapping the test method body."
                            )
                    for child in ast.iter_child_nodes(curr):
                        stack.append(child)

    return errors


ALLOW_SINGLETON_MONKEYPATCH_RE = re.compile(
    r"#\s*(?:cleanroom:\s*allow-singleton-monkeypatch|pragma:\s*allow-singleton-monkeypatch)\b"
)


def check_no_singleton_monkeypatching(
    file_path: str, tree: Optional[ast.AST] = None
) -> list[str]:
    """Check that test modules do not mutate or monkeypatch methods/attributes on live singleton instances."""
    errors: list[str] = []
    if not os.path.exists(file_path) and tree is None:
        return errors

    lines: list[str] = []
    if os.path.exists(file_path):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            pass

    if tree is None:
        try:
            content = "\n".join(lines)
            tree = ast.parse(content, filename=file_path)
        except (SyntaxError, OSError):
            return errors

    tree_body = tree.body if isinstance(tree, ast.Module) else []
    for cls_node in [n for n in tree_body if isinstance(n, ast.ClassDef)]:
        # Skip @fake collaborator classes
        is_fake_cls = False
        for dec in cls_node.decorator_list:
            if (
                isinstance(dec, ast.Call)
                and isinstance(dec.func, ast.Name)
                and dec.func.id == "fake"
            ):
                is_fake_cls = True
        if is_fake_cls:
            continue

        for method in [
            n
            for n in cls_node.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        ]:
            singleton_vars: set[str] = set()
            for stmt in ast.walk(method):
                if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                    val = stmt.value
                    if isinstance(val, ast.Call):
                        is_get_singleton = False
                        if (
                            isinstance(val.func, ast.Name)
                            and val.func.id == "get_singleton"
                        ):
                            is_get_singleton = True
                        elif (
                            isinstance(val.func, ast.Attribute)
                            and val.func.attr == "get_singleton"
                        ):
                            is_get_singleton = True
                        if is_get_singleton:
                            stmt_targets: Sequence[ast.AST] = (
                                stmt.targets
                                if isinstance(stmt, ast.Assign)
                                else [stmt.target]
                            )
                            for tgt in stmt_targets:
                                if isinstance(tgt, ast.Name):
                                    singleton_vars.add(tgt.id)

            for node in ast.walk(method):
                node_targets: Sequence[ast.AST] = []
                if isinstance(node, ast.Assign):
                    node_targets = node.targets
                elif isinstance(node, ast.AnnAssign):
                    node_targets = [node.target]

                for tgt in node_targets:
                    if isinstance(tgt, ast.Attribute):
                        matched = False
                        var_name = ""
                        # Case 1: self.sut.<attr> or cls.sut.<attr>
                        if (
                            isinstance(tgt.value, ast.Attribute)
                            and isinstance(tgt.value.value, ast.Name)
                            and tgt.value.value.id in ("self", "cls")
                            and tgt.value.attr == "sut"
                        ):
                            matched = True
                            var_name = f"{tgt.value.value.id}.sut"
                        # Case 2: singleton_var.<attr>
                        elif (
                            isinstance(tgt.value, ast.Name)
                            and tgt.value.id in singleton_vars
                        ):
                            matched = True
                            var_name = tgt.value.id

                        if matched:
                            lineno = getattr(
                                tgt, "lineno", getattr(node, "lineno", 1)
                            )
                            line_txt = (
                                lines[lineno - 1]
                                if 0 <= lineno - 1 < len(lines)
                                else ""
                            )
                            if not ALLOW_SINGLETON_MONKEYPATCH_RE.search(
                                line_txt
                            ):
                                errors.append(
                                    f"{file_path}:{lineno}: error: monkeypatching method or attribute "
                                    f"'{tgt.attr}' on live singleton instance '{var_name}' is prohibited; "
                                    f"configure test scenarios via domain inputs or declare a '@fake(Protocol)' class"
                                )

                # setattr call
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "setattr"
                ):
                    if len(node.args) >= 2:
                        first_arg = node.args[0]
                        attr_arg = node.args[1]
                        attr_name = (
                            attr_arg.value
                            if isinstance(attr_arg, ast.Constant)
                            and isinstance(attr_arg.value, str)
                            else "attr"
                        )
                        matched = False
                        var_name = ""
                        if (
                            isinstance(first_arg, ast.Attribute)
                            and isinstance(first_arg.value, ast.Name)
                            and first_arg.value.id in ("self", "cls")
                            and first_arg.attr == "sut"
                        ):
                            matched = True
                            var_name = f"{first_arg.value.id}.sut"
                        elif (
                            isinstance(first_arg, ast.Name)
                            and first_arg.id in singleton_vars
                        ):
                            matched = True
                            var_name = first_arg.id

                        if matched:
                            lineno = getattr(node, "lineno", 1)
                            line_txt = (
                                lines[lineno - 1]
                                if 0 <= lineno - 1 < len(lines)
                                else ""
                            )
                            if not ALLOW_SINGLETON_MONKEYPATCH_RE.search(
                                line_txt
                            ):
                                errors.append(
                                    f"{file_path}:{lineno}: error: monkeypatching method or attribute "
                                    f"'{attr_name}' on live singleton instance '{var_name}' is prohibited; "
                                    f"configure test scenarios via domain inputs or declare a '@fake(Protocol)' class"
                                )

    return errors


def check_no_top_level_probes(
    file_path: str,
    tree: Optional[ast.AST] = None,
    error_code: str = "LINT_NO_TOP_LEVEL_PROBE",
) -> list[str]:
    """Check that test and pretense modules do not contain ad-hoc test executions or top-level probe statements."""
    errors: list[str] = []
    if not os.path.exists(file_path) and tree is None:
        return errors

    if tree is None:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=file_path)
        except (SyntaxError, OSError):
            return errors

    if not isinstance(tree, ast.Module):
        return errors

    allowed_types: tuple[type, ...] = (
        ast.Import,
        ast.ImportFrom,
        ast.ClassDef,
        ast.FunctionDef,
        ast.AsyncFunctionDef,
        ast.Assign,
        ast.AnnAssign,
    )
    if hasattr(ast, "TypeAlias"):
        allowed_types = allowed_types + (ast.TypeAlias,)  # type: ignore

    for node in tree.body:
        lineno = getattr(node, "lineno", 1)
        # Allow module docstring or top-level string constant
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            continue
        # Allow sys.path modifications or basic logging setup
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            func = node.value.func
            if isinstance(func, ast.Attribute) and func.attr in (
                "insert",
                "append",
                "basicConfig",
            ):
                continue
        # Allow `if __name__ == "__main__":` or `if TYPE_CHECKING:`
        if isinstance(node, ast.If):
            test = node.test
            if isinstance(test, ast.Compare):
                if isinstance(test.left, ast.Name) and test.left.id == "__name__":
                    continue
            elif isinstance(test, (ast.Name, ast.Attribute)):
                name = getattr(test, "id", None) or getattr(test, "attr", None)
                if name == "TYPE_CHECKING":
                    continue

        # Check for probe variable names in assignments
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            target_names: list[str] = []
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        target_names.append(t.id)
            elif isinstance(node, ast.AnnAssign):
                if isinstance(node.target, ast.Name):
                    target_names.append(node.target.id)
            has_probe = False
            rhs_has_call = node.value is not None and any(
                isinstance(c, ast.Call) for c in ast.walk(node.value)
            )
            for tname in target_names:
                is_probe_result = tname.upper().startswith(
                    ("_PROBE_RESULT", "PROBE_RESULT")
                )
                is_probe_name = (
                    tname.upper().startswith(("_PROBE", "PROBE"))
                    or "probe" in tname.lower()
                )
                if is_probe_result or (rhs_has_call and is_probe_name):
                    errors.append(
                        f"{file_path}:{lineno}: error: Top-level probe variable '{tname}' is prohibited. "
                        "You are not allowed to execute the test suite or run ad-hoc probes. "
                        "Submit work with 'bin/submit' so a downstream QA auditor can execute the test suite on your behalf. "
                        f"({error_code})"
                    )
                    has_probe = True
            if has_probe:
                continue
            continue

        if isinstance(node, ast.ClassDef):
            if (
                node.name.upper().startswith(("_PROBE", "PROBE"))
                or "probe" in node.name.lower()
            ):
                errors.append(
                    f"{file_path}:{lineno}: error: Top-level probe class '{node.name}' is prohibited. "
                    "You are not allowed to execute the test suite or run ad-hoc probes. "
                    "Submit work with 'bin/submit' so a downstream QA auditor can execute the test suite on your behalf. "
                    f"({error_code})"
                )
            continue

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.name.upper().startswith(("_PROBE", "PROBE"))
                or "probe" in node.name.lower()
            ):
                errors.append(
                    f"{file_path}:{lineno}: error: Top-level probe function '{node.name}' is prohibited. "
                    "You are not allowed to execute the test suite or run ad-hoc probes. "
                    "Submit work with 'bin/submit' so a downstream QA auditor can execute the test suite on your behalf. "
                    f"({error_code})"
                )
            continue

        if not isinstance(node, allowed_types):
            errors.append(
                f"{file_path}:{lineno}: error: Top-level statement '{type(node).__name__}' is prohibited. "
                "You are not allowed to execute the test suite or run ad-hoc probes. "
                "Submit work with 'bin/submit' so a downstream QA auditor can execute the test suite on your behalf. "
                f"({error_code})"
            )

    return errors


def _find_python_pkg_root(start_dir: str) -> str:
    """Finds the Python package root (preferring pyproject.toml over inner config markers)."""
    curr = start_dir
    fallback = ""
    markers = (
        "autofab.toml",
        "autofab_roles.toml",
        "cleanroom.toml",
        "cleanroom_roles.toml",
    )
    while curr and curr != os.path.dirname(curr):
        if os.path.isfile(os.path.join(curr, "pyproject.toml")):
            return curr
        if not fallback and (
            any(os.path.isfile(os.path.join(curr, m)) for m in markers)
            or os.path.isdir(os.path.join(curr, "parts"))
        ):
            fallback = curr
        curr = os.path.dirname(curr)
    return fallback


def check_test_imports(lib_pkg: str, file_path: str) -> list[str]:
    """Check that imports in a test module from the lib package use standard package syntax."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except OSError:
        return errors
    pkg_str = lib_pkg
    if os.path.isabs(pkg_str):
        cand_root = _find_python_pkg_root(pkg_str)
        if cand_root:
            pkg_str = os.path.relpath(pkg_str, cand_root)
        else:
            pkg_str = "lib"

    lib_dir = lib_pkg
    if not os.path.isdir(lib_dir):
        cand = lib_dir.replace(".", os.sep)
        if os.path.isdir(cand):
            lib_dir = cand
        elif os.path.exists(file_path):
            abs_mod = os.path.abspath(file_path)
            cand_lib = os.path.join(os.path.dirname(os.path.dirname(abs_mod)), "lib")
            if os.path.isdir(cand_lib):
                lib_dir = cand_lib

    expected_prefix = pkg_str.replace("/", ".").replace("\\", ".").strip(".")
    if expected_prefix == "lib" and os.path.exists(file_path):
        abs_mod = os.path.abspath(file_path)
        cand_lib = os.path.join(os.path.dirname(os.path.dirname(abs_mod)), "lib")
        if os.path.isdir(cand_lib):
            cand_root = _find_python_pkg_root(cand_lib)
            if cand_root:
                rel = os.path.relpath(cand_lib, cand_root).replace("\\", "/")
                derived = rel.replace("/", ".").strip(".")
                if derived != "lib":
                    expected_prefix = derived
                    lib_dir = cand_lib

    is_scoped = expected_prefix != "lib"
    unit_name = os.path.basename(os.path.dirname(lib_dir))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "parts" or alias.name.startswith("parts."):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: bare 'parts' imports are disallowed; must use full package scope 'from {expected_prefix}...'"
                    )
                if is_scoped and (alias.name == "lib" or alias.name.startswith("lib.")):
                    name = alias.name.split(".")[-1]
                    errors.append(
                        f"{file_path}:{node.lineno}: error: import of lib module '{alias.name}' must be 'import {expected_prefix}.{name}' (bare 'lib' imports are disallowed)"
                    )
                elif (
                    is_scoped
                    and expected_prefix != f"{unit_name}.lib"
                    and (
                        alias.name == f"{unit_name}.lib"
                        or alias.name.startswith(f"{unit_name}.lib.")
                    )
                ):
                    name = alias.name.split(".")[-1]
                    errors.append(
                        f"{file_path}:{node.lineno}: error: import of lib module '{alias.name}' must be 'import {expected_prefix}.{name}' (bare '{unit_name}.lib' imports are disallowed)"
                    )
                else:
                    name = alias.name.split(".")[-1]
                    if name and os.path.isfile(os.path.join(lib_dir, name + ".py")):
                        expected_import = f"{expected_prefix}.{name}"
                        allowed_imports = {
                            expected_import,
                        }
                        if not is_scoped:
                            allowed_imports.add(f"{unit_name}.lib.{name}")
                        if alias.name not in allowed_imports:
                            errors.append(
                                f"{file_path}:{node.lineno}: error: import of lib module '{alias.name}' must be 'import {expected_import}'"
                            )
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                if node.module == "parts" or node.module.startswith("parts."):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: bare 'parts' imports are disallowed; must use full package scope 'from {expected_prefix}...'"
                    )
                mod_parts = node.module.split(".")
                name = mod_parts[-1]
                if is_scoped and node.module == "lib":
                    for alias in node.names:
                        errors.append(
                            f"{file_path}:{node.lineno}: error: import of lib module '{alias.name}' must be 'from {expected_prefix}.{alias.name} import ...' or 'from {expected_prefix} import {alias.name}' (bare 'lib' imports are disallowed)"
                        )
                elif is_scoped and node.module.startswith("lib."):
                    errors.append(
                        f"{file_path}:{node.lineno}: error: import of lib module '{node.module}' must be 'from {expected_prefix}.{name} import ...' (bare 'lib' imports are disallowed)"
                    )
                elif (
                    is_scoped
                    and expected_prefix != f"{unit_name}.lib"
                    and (
                        node.module == f"{unit_name}.lib"
                        or node.module.startswith(f"{unit_name}.lib.")
                    )
                ):
                    if node.module == f"{unit_name}.lib":
                        for alias in node.names:
                            errors.append(
                                f"{file_path}:{node.lineno}: error: import of lib module '{alias.name}' must be 'from {expected_prefix}.{alias.name} import ...' or 'from {expected_prefix} import {alias.name}' (bare '{unit_name}.lib' imports are disallowed)"
                            )
                    else:
                        errors.append(
                            f"{file_path}:{node.lineno}: error: import of lib module '{node.module}' must be 'from {expected_prefix}.{name} import ...' (bare '{unit_name}.lib' imports are disallowed)"
                        )
                elif os.path.isfile(os.path.join(lib_dir, name + ".py")):
                    expected_mod = f"{expected_prefix}.{name}"
                    allowed_mods = {
                        expected_mod,
                        expected_prefix,
                    }
                    if not is_scoped:
                        allowed_mods.add(f"{unit_name}.lib.{name}")
                        allowed_mods.add(f"{unit_name}.lib")
                    if node.module not in allowed_mods:
                        errors.append(
                            f"{file_path}:{node.lineno}: error: import of lib module '{node.module}' must be 'from {expected_mod} import ...'"
                        )
    return errors


STDLIB_MODULES = {
    "os",
    "sys",
    "json",
    "shutil",
    "pathlib",
    "subprocess",
    "time",
    "datetime",
    "requests",
    "urllib",
    "re",
    "math",
    "io",
    "tempfile",
    "glob",
    "hashlib",
    "random",
    "socket",
    "http",
    "logging",
    "asyncio",
    "threading",
    "multiprocessing",
}


def check_test_mocks(file_path: str) -> list[str]:
    """Check that patch() calls in test modules do not target standard library
    modules directly, the module or class under test is never mocked, and @patch
    decorators have matching parameters on the test method."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except OSError:
        return errors

    base = os.path.basename(file_path)
    target_stem = base[:-8] if base.endswith("_test.py") else ""
    target_camel = ""
    if target_stem:
        prefix = target_stem[:-5] if target_stem.endswith("_impl") else target_stem
        target_camel = "".join(part.capitalize() for part in prefix.split("_"))

    for node in ast.walk(tree):
        # 1. Check for mock or redefined classes of the system under test
        if isinstance(node, ast.ClassDef) and target_camel:
            forbidden_sut_names = {target_camel, f"{target_camel}Impl"}
            forbidden_mock_names = {f"Mock{target_camel}", f"Mock{target_camel}Impl"}
            if node.name in forbidden_sut_names:
                errors.append(
                    f"{file_path}:{node.lineno}: error: test module must not define class '{node.name}' under test; import it from 'lib.{target_stem}'"
                )
            elif node.name in forbidden_mock_names:
                errors.append(
                    f"{file_path}:{node.lineno}: error: class under test '{target_camel}' must never be mocked; only collaborator interfaces may be mocked (found '{node.name}')"
                )

        # 2. Check patch calls (both function calls and decorators)
        if isinstance(node, ast.Call):
            is_patch = False
            if isinstance(node.func, ast.Name) and node.func.id == "patch":
                is_patch = True
            elif isinstance(node.func, ast.Attribute) and node.func.attr == "patch":
                is_patch = True

            if is_patch and node.args:
                first_arg = node.args[0]
                if isinstance(first_arg, ast.Constant) and isinstance(
                    first_arg.value, str
                ):
                    target = first_arg.value
                    prefix = target.split(".")[0]
                    if prefix in STDLIB_MODULES:
                        errors.append(
                            f"{file_path}:{node.lineno}: error: patch('{target}') targets standard library directly; "
                            f"patch where it is looked up in the module under test (e.g. 'lib.<module>.{target}')"
                        )
                    elif target_stem and target == f"lib.{target_stem}":
                        errors.append(
                            f"{file_path}:{node.lineno}: error: module under test 'lib.{target_stem}' must not be mocked"
                        )
                    elif target_camel and target in (
                        f"lib.{target_stem}.{target_camel}",
                        f"lib.{target_stem}.{target_camel}Impl",
                    ):
                        errors.append(
                            f"{file_path}:{node.lineno}: error: class under test '{target_camel}' must not be mocked"
                        )

        # 3. Check test method decorator arity
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            injected_patches = 0
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call):
                    is_patch = False
                    if isinstance(dec.func, ast.Name) and dec.func.id == "patch":
                        is_patch = True
                    elif (
                        isinstance(dec.func, ast.Attribute) and dec.func.attr == "patch"
                    ):
                        is_patch = True
                    if is_patch:
                        # If 'new' keyword arg is provided, patch does NOT inject a parameter
                        has_new = any(kw.arg == "new" for kw in dec.keywords)
                        if not has_new:
                            injected_patches += 1
            if injected_patches > 0:
                param_count = len(node.args.args)
                has_self = param_count > 0 and node.args.args[0].arg == "self"
                mock_params = (param_count - 1) if has_self else param_count
                if mock_params < injected_patches:
                    errors.append(
                        f"{file_path}:{node.lineno}: error: method '{node.name}' has {injected_patches} @patch "
                        f"decorator(s) injecting mocks, but only {mock_params} parameter(s) besides self"
                    )

    return errors


def check_test_structure(file_path: str) -> list[str]:
    """Check that the test module defines at least one unittest.TestCase subclass
    containing at least one test method (starting with 'test_')."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except OSError:
        return errors

    test_method_count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(
                    item, (ast.FunctionDef, ast.AsyncFunctionDef)
                ) and item.name.startswith("test_"):
                    test_method_count += 1

    if test_method_count == 0:
        errors.append(
            f"{file_path}: error: test module must define at least one test method starting with 'test_'"
        )
    return errors


def check_test_getattr(file_path: str) -> list[str]:
    """Check that test modules do not use getattr(), setattr(), or hasattr(), do not access
    attributes or methods on cast(Any, ...), and do not access private members on
    target or collaborator objects; tests must adhere strictly to the static
    contracts in low/*.pyi rather than using dynamic reflection or white-box hacks."""
    errors: list[str] = []
    if not os.path.exists(file_path):
        return errors
    base = os.path.basename(file_path)
    if not base.endswith("_test.py"):
        return errors
    try:
        with open(file_path, encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except (OSError, SyntaxError):
        return errors

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn_name = None
            if isinstance(node.func, ast.Name):
                fn_name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                fn_name = node.func.attr
            if fn_name in ("getattr", "setattr", "hasattr"):
                errors.append(
                    f"{file_path}:{node.lineno}: error: test module must not use '{fn_name}()'; "
                    "tests must adhere strictly to the static contracts in low/*.pyi rather than using dynamic reflection"
                )
        elif isinstance(node, ast.Attribute):
            is_cast_any = False
            if isinstance(node.value, ast.Call):
                call_fn = None
                if isinstance(node.value.func, ast.Name):
                    call_fn = node.value.func.id
                elif isinstance(node.value.func, ast.Attribute):
                    call_fn = node.value.func.attr
                if call_fn == "cast" and len(node.value.args) >= 1:
                    first_dump = ast.dump(node.value.args[0])
                    if "Any" in first_dump:
                        is_cast_any = True
            if is_cast_any:
                errors.append(
                    f"{file_path}:{node.lineno}: error: test module must not access attribute or method '{node.attr}' on 'cast(Any, ...)'; "
                    "tests must interact with targets through typed contracts in low/*.pyi"
                )
            if node.attr.startswith("_") and not (
                node.attr.startswith("__") and node.attr.endswith("__")
            ):
                is_self_or_cls = False
                if isinstance(node.value, ast.Name) and node.value.id in (
                    "self",
                    "cls",
                ):
                    is_self_or_cls = True
                if not is_self_or_cls:
                    errors.append(
                        f"{file_path}:{node.lineno}: error: test module must not access private member '{node.attr}' on target or collaborator object; "
                        "tests must adhere strictly to public contracts in low/*.pyi"
                    )
    errors.sort(
        key=lambda s: (
            int(s.split(":")[1])
            if len(s.split(":")) > 1 and s.split(":")[1].isdigit()
            else 0
        )
    )
    return errors


def check_banned_skips(
    file_path: str,
    tree: Optional[ast.AST] = None,
    error_code: str = "TEST_LINT_NO_SKIP",
) -> list[str]:
    """Check that tests do not use test-skipping mechanisms (@unittest.skip*, SkipTest, __unittest_skip__)."""
    errors: list[str] = []
    if tree is None:
        if not os.path.exists(file_path):
            return errors
        try:
            with open(file_path, encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=file_path)
        except (OSError, SyntaxError):
            return errors

    banned_decorators = {
        "skip",
        "skipIf",
        "skipUnless",
        "unittest.skip",
        "unittest.skipIf",
        "unittest.skipUnless",
        "pytest.mark.skip",
        "pytest.mark.skipif",
    }

    def _get_call_name(node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        elif isinstance(node, ast.Attribute):
            val_name = _get_call_name(node.value)
            return f"{val_name}.{node.attr}" if val_name else node.attr
        return ""

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for dec in node.decorator_list:
                dec_func = dec.func if isinstance(dec, ast.Call) else dec
                name = _get_call_name(dec_func)
                if name in banned_decorators or name.endswith(
                    (".skip", ".skipIf", ".skipUnless")
                ):
                    errors.append(
                        f"{file_path}:{dec.lineno}: error [{error_code}]: "
                        f"Skipping tests via '@{name}' is strictly prohibited. "
                        "All tests must execute unconditionally against concrete contracts or fakes."
                    )
        elif isinstance(node, ast.Call):
            call_name = _get_call_name(node.func)
            if call_name == "setattr" and len(node.args) >= 2:
                if isinstance(node.args[1], ast.Constant) and str(
                    node.args[1].value
                ) in ("__unittest_skip__", "__unittest_skip_why__"):
                    errors.append(
                        f"{file_path}:{node.lineno}: error [{error_code}]: "
                        "Manipulating '__unittest_skip__' is strictly prohibited. "
                        "All tests must execute unconditionally against concrete contracts or fakes."
                    )
            elif call_name in ("pytest.skip", "unittest.SkipTest", "SkipTest"):
                errors.append(
                    f"{file_path}:{node.lineno}: error [{error_code}]: "
                    f"Calling '{call_name}' is strictly prohibited. "
                    "All tests must execute unconditionally against concrete contracts or fakes."
                )
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and target.attr in (
                    "__unittest_skip__",
                    "__unittest_skip_why__",
                ):
                    errors.append(
                        f"{file_path}:{node.lineno}: error [{error_code}]: "
                        f"Assigning to '{target.attr}' is strictly prohibited. "
                        "All tests must execute unconditionally against concrete contracts or fakes."
                    )
                elif isinstance(target, ast.Name) and target.id in (
                    "__unittest_skip__",
                    "__unittest_skip_why__",
                ):
                    errors.append(
                        f"{file_path}:{node.lineno}: error [{error_code}]: "
                        f"Assigning to '{target.id}' is strictly prohibited. "
                        "All tests must execute unconditionally against concrete contracts or fakes."
                    )
        elif isinstance(node, ast.Raise):
            if node.exc is not None:
                exc_call = node.exc.func if isinstance(node.exc, ast.Call) else node.exc
                name = _get_call_name(exc_call)
                if "SkipTest" in name:
                    errors.append(
                        f"{file_path}:{node.lineno}: error [{error_code}]: "
                        f"Raising '{name}' is strictly prohibited. "
                        "All tests must execute unconditionally against concrete contracts or fakes."
                    )
    return errors


def check_test_dry_run(lib_pkg: str, module_path: str) -> list[str]:
    """Perform a dry-run test discovery/load to verify that the test module
    imports cleanly and loads into unittest without runtime import/decorator crashes."""
    errors: list[str] = []
    if not os.path.exists(module_path):
        return errors

    lib_parent = os.path.dirname(lib_pkg) or "."
    test_dir = os.path.dirname(module_path) or "."
    mod_stem = os.path.splitext(os.path.basename(module_path))[0]

    ws_root = os.path.abspath(".")

    try:
        from support.lib import app_info

        descriptors = app_info.get_role_descriptors()
    except Exception:
        try:
            from autofab_py.support.lib import app_info

            descriptors = app_info.get_role_descriptors()
        except Exception:
            descriptors = (".autofab_role.json", ".cleanroom_role.json")

    parent_name = os.path.basename(os.path.dirname(ws_root))
    is_role_ws = (
        any(os.path.isfile(os.path.join(ws_root, d)) for d in descriptors)
        or "role_workspaces" in parent_name
    )

    repo_root: Optional[str] = (
        os.environ.get("AUTOFAB_MAIN_ROOT")
        or os.environ.get("CLEANROOM_MAIN_ROOT")
        or os.environ.get("BUILD_WORKSPACE_DIRECTORY")
    )
    if not repo_root or not os.path.isdir(repo_root) or "site-packages" in repo_root:
        repo_root = None
        cand_p = Path(__file__).resolve().parent
        while cand_p and cand_p != cand_p.parent:
            if cand_p.name in ("site-packages", "dist-packages", ".venv", "venv"):
                cand_p = cand_p.parent
                continue
            if (cand_p / ".git").is_dir() or any(
                (cand_p / m).is_file() for m in ("autofab.toml", "cleanroom.toml")
            ):
                repo_root = str(cand_p)
                break
            cand_p = cand_p.parent

    # Prioritize workspace paths (test directory, workspace root, and workspace packages)
    prioritized_dirs: list[str] = [
        os.path.abspath(test_dir),
        ws_root,
    ]
    pkg_top = lib_pkg.replace("\\", "/").split("/")[0] if lib_pkg else ""
    if pkg_top and os.path.exists(module_path):
        curr = os.path.abspath(os.path.dirname(module_path))
        while curr and curr != os.path.dirname(curr):
            if os.path.isdir(os.path.join(curr, pkg_top)):
                if curr not in prioritized_dirs:
                    prioritized_dirs.append(curr)
                break
            curr = os.path.dirname(curr)

    if os.path.isdir(ws_root):
        for entry in os.listdir(ws_root):
            cand = os.path.join(ws_root, entry)
            if os.path.isdir(cand) and not entry.startswith(
                (".", "bazel-", "venv", "__pycache__")
            ):
                if cand not in prioritized_dirs:
                    prioritized_dirs.append(cand)
                parts_dir = os.path.join(cand, "parts")
                if os.path.isdir(parts_dir) and parts_dir not in prioritized_dirs:
                    prioritized_dirs.append(parts_dir)
                sup = os.path.join(cand, "support", "lib")
                if os.path.isdir(sup) and sup not in prioritized_dirs:
                    prioritized_dirs.append(sup)

    # Append fallback paths from canonical repository root only when NOT in an isolated role workspace
    if (
        not is_role_ws
        and repo_root
        and os.path.isdir(repo_root)
        and repo_root != ws_root
    ):
        if repo_root not in prioritized_dirs:
            prioritized_dirs.append(repo_root)
        try:
            for entry in os.listdir(repo_root):
                cand = os.path.join(repo_root, entry)
                if os.path.isdir(cand) and not entry.startswith(
                    (".", "bazel-", "venv", "__pycache__")
                ):
                    has_parts = os.path.isdir(os.path.join(cand, "parts"))
                    sup = os.path.join(cand, "support", "lib")
                    has_sup = os.path.isdir(sup)
                    if has_parts or has_sup:
                        if cand not in prioritized_dirs:
                            prioritized_dirs.append(cand)
                        if has_sup and sup not in prioritized_dirs:
                            prioritized_dirs.append(sup)
        except OSError:
            pass

    if repo_root and os.path.isdir(repo_root):
        repo_abs = os.path.abspath(repo_root)
        if repo_abs not in prioritized_dirs:
            prioritized_dirs.append(repo_abs)

    dirs_repr = repr([os.path.abspath(d) for d in prioritized_dirs])
    cmd = [
        sys.executable,
        "-c",
        (
            f"import sys, os, unittest; "
            f"sys.path = {dirs_repr} + [p for p in sys.path if p not in {dirs_repr}]; "
            f"import importlib; "
            f"mod = importlib.import_module('{mod_stem}'); "
            f"suite = unittest.defaultTestLoader.loadTestsFromModule(mod)"
        ),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if res.returncode != 0:
            err_msg = res.stderr.strip() or res.stdout.strip()
            errors.append(
                f"{module_path}: error: dry-run test collection failed:\n{err_msg}"
            )
    except subprocess.TimeoutExpired:
        errors.append(
            f"{module_path}: error: dry-run test collection timed out after 10s"
        )
    except Exception as e:
        errors.append(
            f"{module_path}: error: dry-run test collection execution error: {e}"
        )

    return errors


def extract_public_types(file_path: str) -> dict[str, int]:
    """Extract top-level public types (classes, type aliases, and type assignments)
    defined in a Python or .pyi file, mapping each type name to its definition line number.
    Private types (prefixed with '_') and non-type constants (ALL_CAPS) are ignored."""
    if not os.path.exists(file_path):
        return {}
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except (OSError, SyntaxError, UnicodeDecodeError):
        return {}

    types: dict[str, int] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if not node.name.startswith("_"):
                types[node.name] = node.lineno
        elif hasattr(ast, "TypeAlias") and isinstance(node, ast.TypeAlias):
            alias_name = (
                node.name.id if isinstance(node.name, ast.Name) else str(node.name)
            )
            if not alias_name.startswith("_"):
                types[alias_name] = node.lineno
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and not t.id.startswith("_"):
                    if t.id[0].isupper() and any(c.islower() for c in t.id):
                        types[t.id] = node.lineno
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and not node.target.id.startswith("_"):
                if node.target.id[0].isupper() and any(
                    c.islower() for c in node.target.id
                ):
                    types[node.target.id] = node.lineno
    return types


def extract_public_functions(file_path: str) -> dict[str, int]:
    """Extract top-level public functions defined in a Python or .pyi file,
    mapping each function name to its definition line number.
    Private functions (prefixed with '_') and dunder methods are ignored."""
    if not os.path.exists(file_path):
        return {}
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=file_path)
    except (OSError, SyntaxError, UnicodeDecodeError):
        return {}

    funcs: dict[str, int] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_"):
                funcs[node.name] = node.lineno
    return funcs


def find_spec_pyi(
    module_path: str,
    pyi_path: Optional[str] = None,
    pyi_deps: Sequence[str] = (),
    build_path: Optional[str] = None,
) -> Optional[str]:
    """Locate the low-level specification .pyi file corresponding to a module."""
    if pyi_path and os.path.isfile(pyi_path):
        return pyi_path
    base = os.path.basename(module_path)
    stem = base[:-3] if base.endswith(".py") else base
    stems_to_try = [stem]
    if stem.endswith("_test"):
        stems_to_try.append(stem[:-5])

    for s in stems_to_try:
        spec_name = f"{s}.pyi"
        for p in pyi_deps:
            if os.path.basename(p) == spec_name and os.path.isfile(p):
                return p
        module_dir = os.path.dirname(module_path)
        search_dirs = [
            os.path.join(module_dir, "..", "low"),
            os.path.join(module_dir, "..", "grounding"),
            os.path.join(module_dir, "..", "specs", "grounding"),
        ]
        if build_path:
            bp_dir = os.path.dirname(build_path)
            search_dirs.append(os.path.join(bp_dir, "..", "low"))
            search_dirs.append(os.path.join(bp_dir, "..", "grounding"))
            search_dirs.append(os.path.join(bp_dir, "..", "specs", "grounding"))

        for d in search_dirs:
            candidate = os.path.join(d, spec_name)
            if os.path.isfile(candidate):
                return candidate

        curr = os.path.abspath(module_dir)
        while curr and curr != os.path.dirname(curr):
            direct = os.path.join(curr, "low", spec_name)
            if os.path.isfile(direct):
                return direct
            parts_dir = os.path.join(curr, "parts")
            if os.path.isdir(parts_dir):
                for cand in Path(parts_dir).glob(f"*/low/{spec_name}"):
                    if cand.is_file():
                        return str(cand)
            for cand in Path(curr).glob(f"*/parts/*/low/{spec_name}"):
                if cand.is_file():
                    return str(cand)
            curr = os.path.dirname(curr)

    return None


def check_public_types(
    module_path: str,
    pyi_path: Optional[str] = None,
    pyi_deps: Sequence[str] = (),
    build_path: Optional[str] = None,
) -> list[str]:
    """Check that only types declared in the grounding specification are defined
    in the library code without a preceding underscore, and that all declared types
    are defined in the library code."""
    errors: list[str] = []
    base = os.path.basename(module_path)
    if not base.endswith(".py") or base.endswith("_asm.py"):
        return errors
    if not os.path.exists(module_path):
        return errors

    spec_file = find_spec_pyi(
        module_path, pyi_path=pyi_path, pyi_deps=pyi_deps, build_path=build_path
    )
    if not spec_file:
        return errors

    expected_types = extract_public_types(spec_file)
    actual_types = extract_public_types(module_path)
    spec_display = os.path.basename(spec_file)

    # Extra public types in library module
    for name, lineno in sorted(actual_types.items()):
        if name not in expected_types:
            errors.append(
                f"{module_path}:{lineno}: error: public type '{name}' is defined in library code "
                f"but is not declared in grounding specification '{spec_display}'; "
                f"helper types must be prefixed with an underscore (e.g. '_{name}')"
            )

    # Missing public types in library module
    for name in sorted(expected_types.keys()):
        if name not in actual_types:
            errors.append(
                f"{module_path}: error: type '{name}' declared in grounding specification "
                f"'{spec_display}' is not defined in library code"
            )

    return errors


def check_public_functions(
    module_path: str,
    pyi_path: Optional[str] = None,
    pyi_deps: Sequence[str] = (),
    build_path: Optional[str] = None,
) -> list[str]:
    """Check that only functions declared in the grounding specification are defined
    in interface library code without a preceding underscore, and that all declared functions
    are defined in the library code."""
    errors: list[str] = []
    base = os.path.basename(module_path)
    if (
        not base.endswith(".py")
        or base.endswith("_asm.py")
        or base.endswith("_impl.py")
    ):
        return errors
    if not os.path.exists(module_path):
        return errors

    spec_file = find_spec_pyi(
        module_path, pyi_path=pyi_path, pyi_deps=pyi_deps, build_path=build_path
    )
    if not spec_file:
        return errors

    expected_funcs = extract_public_functions(spec_file)
    actual_funcs = extract_public_functions(module_path)
    spec_display = os.path.basename(spec_file)

    # Extra public functions in interface module
    for name, lineno in sorted(actual_funcs.items()):
        if name not in expected_funcs:
            errors.append(
                f"{module_path}:{lineno}: error: public function '{name}' is defined in interface module "
                f"but is not declared in grounding specification '{spec_display}'; "
                f"interface modules must not contain uncontracted runtime functions"
            )

    # Missing public functions in interface module
    for name in sorted(expected_funcs.keys()):
        if name not in actual_funcs:
            errors.append(
                f"{module_path}: error: function '{name}' declared in grounding specification "
                f"'{spec_display}' is not defined in library code"
            )

    return errors


def _is_allowed_nominal_or_typevar(node: Optional[ast.AST]) -> bool:
    """Return True if the node is a NewType or TypeVar creation call."""
    if node is None or not isinstance(node, ast.Call):
        return False
    func = node.func
    allowed_names = ("NewType", "TypeVar", "ParamSpec", "TypeVarTuple")
    if isinstance(func, ast.Name) and func.id in allowed_names:
        return True
    if isinstance(func, ast.Attribute) and func.attr in allowed_names:
        return True
    return False


def _is_union_type(node: Optional[ast.AST]) -> bool:
    """Return True if the node represents a Union type (A | B or Union[...])."""
    if node is None:
        return False
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return True
    if isinstance(node, ast.Subscript):
        val = node.value
        if isinstance(val, ast.Name) and val.id in ("Union", "Optional"):
            return True
        if isinstance(val, ast.Attribute) and val.attr in ("Union", "Optional"):
            return True
    return False


def check_pyi_no_aliases(pyi_path: str) -> list[str]:
    """Check that grounding specification (.pyi) files contain no module-level non-union type aliases."""
    errors: list[str] = []
    if not os.path.exists(pyi_path):
        return errors
    try:
        with open(pyi_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=pyi_path)
    except (OSError, SyntaxError, UnicodeDecodeError):
        return errors

    for node in tree.body:
        if isinstance(node, ast.Assign):
            if _is_allowed_nominal_or_typevar(node.value) or _is_union_type(node.value):
                continue
            for t in node.targets:
                target_name = t.id if isinstance(t, ast.Name) else ast.unparse(t)
                if target_name.startswith("__"):
                    continue
                errors.append(
                    f"{pyi_path}:{node.lineno}: error: type aliasing is not permitted in "
                    f"grounding specifications ('{target_name}'); use canonical domain types directly"
                )
        elif isinstance(node, ast.AnnAssign):
            if _is_allowed_nominal_or_typevar(node.value) or _is_union_type(node.value):
                continue
            # A typed constant or variable declaration (e.g. `NAME: type = ...` or `NAME: type`) is not a type alias.
            # An AnnAssign is only a type alias if it is explicitly annotated with TypeAlias or type,
            # or if it is not an ellipsis/literal constant stub.
            is_type_alias_ann = False
            ann = node.annotation
            if isinstance(ann, ast.Name) and ann.id in ("TypeAlias", "type"):
                is_type_alias_ann = True
            elif isinstance(ann, ast.Attribute) and ann.attr in ("TypeAlias", "type"):
                is_type_alias_ann = True
            elif isinstance(ann, ast.Subscript):
                val = ann.value
                if isinstance(val, ast.Name) and val.id == "type":
                    is_type_alias_ann = True
                elif isinstance(val, ast.Attribute) and val.attr == "type":
                    is_type_alias_ann = True

            if not is_type_alias_ann:
                if node.value is None or (
                    isinstance(node.value, ast.Constant)
                    and (
                        node.value.value is ...
                        or isinstance(node.value.value, (str, int, float, bool, bytes))
                    )
                ):
                    continue

            target_name = (
                node.target.id
                if isinstance(node.target, ast.Name)
                else ast.unparse(node.target)
            )
            if target_name.startswith("__"):
                continue
            errors.append(
                f"{pyi_path}:{node.lineno}: error: type aliasing is not permitted in "
                f"grounding specifications ('{target_name}'); use canonical domain types directly"
            )
        elif hasattr(ast, "TypeAlias") and isinstance(node, ast.TypeAlias):
            if _is_union_type(node.value):
                continue
            alias_name = (
                node.name.id if isinstance(node.name, ast.Name) else str(node.name)
            )
            errors.append(
                f"{pyi_path}:{node.lineno}: error: type aliasing is not permitted in "
                f"grounding specifications ('{alias_name}'); use canonical domain types directly"
            )
    return errors


def _get_unqualified_name(node: Optional[ast.AST]) -> Optional[str]:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _flatten_bitor(node: ast.BinOp) -> list[ast.AST]:
    parts: list[ast.AST] = []
    if isinstance(node.left, ast.BinOp) and isinstance(node.left.op, ast.BitOr):
        parts.extend(_flatten_bitor(node.left))
    else:
        parts.append(node.left)
    if isinstance(node.right, ast.BinOp) and isinstance(node.right.op, ast.BitOr):
        parts.extend(_flatten_bitor(node.right))
    else:
        parts.append(node.right)
    return parts


def _extract_elements(node: ast.AST) -> list[ast.AST]:
    if isinstance(node, ast.Tuple):
        return list(node.elts)
    return [node]


def _normalize_union(parts: list[str]) -> str:
    flattened: list[str] = []
    for p in parts:
        if p.startswith("Union[") and p.endswith("]"):
            flattened.extend([x.strip() for x in p[6:-1].split(",")])
        else:
            flattened.append(p)
    return f"Union[{', '.join(sorted(set(flattened)))}]"


def normalize_ast_type(node: Optional[ast.AST]) -> str:
    """Normalize a type annotation AST node to a canonical representation for alignment comparison."""
    if node is None:
        return ""
    if isinstance(node, ast.Constant):
        if node.value is None:
            return "None"
        if node.value is Ellipsis:
            return "..."
        if isinstance(node.value, str):
            try:
                sub = ast.parse(node.value, mode="eval")
                return normalize_ast_type(sub.body)
            except Exception:
                return node.value
        return str(node.value)
    if isinstance(node, ast.Name):
        name = node.id
        builtin_map = {
            "List": "list",
            "Dict": "dict",
            "Set": "set",
            "Tuple": "tuple",
            "FrozenSet": "frozenset",
            "Type": "type",
        }
        return builtin_map.get(name, name)
    if isinstance(node, ast.Attribute):
        attr = node.attr
        builtin_map = {
            "List": "list",
            "Dict": "dict",
            "Set": "set",
            "Tuple": "tuple",
            "FrozenSet": "frozenset",
            "Type": "type",
        }
        return builtin_map.get(attr, attr)
    if isinstance(node, ast.List):
        return f"[{', '.join(normalize_ast_type(e) for e in node.elts)}]"
    if isinstance(node, ast.Tuple):
        return f"({', '.join(normalize_ast_type(e) for e in node.elts)})"
    if isinstance(node, ast.Subscript):
        val_name = _get_unqualified_name(node.value)
        if val_name == "Optional":
            inner = normalize_ast_type(node.slice)
            return _normalize_union([inner, "None"])
        if val_name == "Union":
            inners = _extract_elements(node.slice)
            return _normalize_union([normalize_ast_type(i) for i in inners])
        val_norm = normalize_ast_type(node.value)
        slice_elems = _extract_elements(node.slice)
        norm_elems = [normalize_ast_type(e) for e in slice_elems]
        return f"{val_norm}[{', '.join(norm_elems)}]"
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        parts = _flatten_bitor(node)
        return _normalize_union([normalize_ast_type(p) for p in parts])
    return ast.unparse(node)


def _is_property_setter(node: ast.AST) -> bool:
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    for d in node.decorator_list:
        if isinstance(d, ast.Attribute) and d.attr == "setter":
            return True
    return False


def _get_hierarchy_contract_members(
    cdef: ast.ClassDef,
    dep_trees: Sequence[ast.AST],
    visited: Optional[set[str]] = None,
) -> tuple[set[str], set[str]]:
    """Recursively collect declared method names and field names for a class and its base protocols."""
    if visited is None:
        visited = set()
    if cdef.name in visited:
        return set(), set()
    visited.add(cdef.name)

    methods: set[str] = set()
    fields: set[str] = set()
    for item in cdef.body:
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            methods.add(item.name)
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            fields.add(item.target.id)

    for base in cdef.bases:
        base_name: Optional[str] = None
        if isinstance(base, ast.Name):
            base_name = base.id
        elif isinstance(base, ast.Attribute):
            base_name = base.attr
        elif isinstance(base, ast.Subscript):
            if isinstance(base.value, ast.Name):
                base_name = base.value.id
            elif isinstance(base.value, ast.Attribute):
                base_name = base.value.attr
        if not base_name or base_name in (
            "Protocol",
            "Generic",
            "Singleton",
            "InTier",
            "object",
        ):
            continue
        for tree in dep_trees:
            for n in getattr(tree, "body", []):
                if isinstance(n, ast.ClassDef) and n.name == base_name:
                    b_meths, b_fields = _get_hierarchy_contract_members(
                        n, dep_trees, visited
                    )
                    methods.update(b_meths)
                    fields.update(b_fields)
    return methods, fields


def check_signature_alignment(
    module_path: str,
    pyi_path: Optional[str] = None,
    pyi_deps: Sequence[str] = (),
    build_path: Optional[str] = None,
) -> list[str]:
    """Check that methods, properties, and dataclass fields in library code (.py)
    have type signatures aligned with the corresponding grounding specification (.pyi)."""
    errors: list[str] = []
    base = os.path.basename(module_path)
    if not base.endswith(".py") or base.endswith("_asm.py"):
        return errors
    if not os.path.exists(module_path):
        return errors

    spec_file = find_spec_pyi(
        module_path, pyi_path=pyi_path, pyi_deps=pyi_deps, build_path=build_path
    )
    if not spec_file or not os.path.exists(spec_file):
        return errors

    errors.extend(check_pyi_no_aliases(spec_file))

    try:
        with open(module_path, "r", encoding="utf-8") as f:
            py_tree = ast.parse(f.read(), filename=module_path)
        with open(spec_file, "r", encoding="utf-8") as f:
            pyi_tree = ast.parse(f.read(), filename=spec_file)
    except (OSError, SyntaxError, UnicodeDecodeError):
        return errors

    dep_trees: list[ast.AST] = [pyi_tree]
    seen_pyi: set[str] = {os.path.abspath(spec_file)}
    spec_dir = os.path.dirname(spec_file)
    cand_pyi_paths: list[str] = list(pyi_deps)
    if os.path.isdir(spec_dir):
        cand_pyi_paths.extend(
            [
                os.path.join(spec_dir, f)
                for f in os.listdir(spec_dir)
                if f.endswith(".pyi")
            ]
        )
    for p in cand_pyi_paths:
        abs_p = os.path.abspath(p)
        if abs_p in seen_pyi or not os.path.isfile(abs_p):
            continue
        seen_pyi.add(abs_p)
        try:
            with open(abs_p, "r", encoding="utf-8") as f:
                dep_trees.append(ast.parse(f.read(), filename=abs_p))
        except (OSError, SyntaxError, UnicodeDecodeError):
            pass

    spec_display = os.path.basename(spec_file)
    spec_classes = {
        n.name: n
        for n in pyi_tree.body
        if isinstance(n, ast.ClassDef) and not n.name.startswith("_")
    }
    py_classes = {
        n.name: n
        for n in py_tree.body
        if isinstance(n, ast.ClassDef) and not n.name.startswith("_")
    }

    for cname, s_cls in spec_classes.items():
        if cname not in py_classes:
            continue
        p_cls = py_classes[cname]

        s_bases = [ast.unparse(b) for b in s_cls.bases]
        p_bases = [ast.unparse(b) for b in p_cls.bases]
        norm_s_bases = [b.replace("InTier[", "Singleton[") for b in s_bases]
        norm_p_bases = [b.replace("InTier[", "Singleton[") for b in p_bases]
        missing_bases = [
            b for b, nb in zip(s_bases, norm_s_bases) if nb not in norm_p_bases
        ]
        extra_bases = [
            b for b, nb in zip(p_bases, norm_p_bases) if nb not in norm_s_bases
        ]
        if missing_bases or extra_bases:
            diag_parts = []
            if missing_bases:
                diag_parts.append(f"missing base(s) {', '.join(missing_bases)}")
            if extra_bases:
                diag_parts.append(f"unexpected base(s) {', '.join(extra_bases)}")
            errors.append(
                f"{module_path}:{p_cls.lineno}: error: class '{cname}' inheritance hierarchy does not match specification '{spec_display}': {'; '.join(diag_parts)}"
            )

        contract_methods, contract_fields = _get_hierarchy_contract_members(
            s_cls, dep_trees
        )
        for item in p_cls.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not item.name.startswith("_") and item.name != "initialize":
                    if (
                        item.name not in contract_methods
                        and item.name not in contract_fields
                    ):
                        errors.append(
                            f"{module_path}:{item.lineno}: error: class '{cname}' defines uncontracted public method '{item.name}()' not declared in specification '{spec_display}'"
                        )

        s_methods: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
        for n in s_cls.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not _is_property_setter(n):
                    s_methods[n.name] = n

        p_methods: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
        for n in p_cls.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not _is_property_setter(n):
                    p_methods[n.name] = n

        for mname, s_meth in s_methods.items():
            if mname.startswith("_") and not mname.startswith("__init__"):
                continue
            if mname not in p_methods:
                continue
            p_meth = p_methods[mname]

            s_ret = normalize_ast_type(s_meth.returns)
            p_ret = normalize_ast_type(p_meth.returns)
            if s_ret and p_ret and s_ret != p_ret:
                errors.append(
                    f"{module_path}:{p_meth.lineno}: error: return type mismatch in '{cname}.{mname}': "
                    f"specification '{spec_display}' declares '{s_ret}', implementation defines '{p_ret}'"
                )

            s_args = [a for a in s_meth.args.args if a.arg not in ("self", "cls")]
            p_args = [a for a in p_meth.args.args if a.arg not in ("self", "cls")]
            if len(s_args) == len(p_args):
                for sa, pa in zip(s_args, p_args):
                    if sa.arg != pa.arg:
                        errors.append(
                            f"{module_path}:{p_meth.lineno}: error: parameter name mismatch in '{cname}.{mname}': "
                            f"specification '{spec_display}' declares '{sa.arg}', implementation defines '{pa.arg}'"
                        )
                    sa_ann = normalize_ast_type(sa.annotation)
                    pa_ann = normalize_ast_type(pa.annotation)
                    if sa_ann and pa_ann and sa_ann != pa_ann:
                        errors.append(
                            f"{module_path}:{p_meth.lineno}: error: parameter '{sa.arg}' type mismatch in '{cname}.{mname}': "
                            f"specification '{spec_display}' declares '{sa_ann}', implementation defines '{pa_ann}'"
                        )

        s_fields = {
            n.target.id: n
            for n in s_cls.body
            if isinstance(n, ast.AnnAssign)
            and isinstance(n.target, ast.Name)
            and not n.target.id.startswith("_")
        }
        p_fields = {
            n.target.id: n
            for n in p_cls.body
            if isinstance(n, ast.AnnAssign)
            and isinstance(n.target, ast.Name)
            and not n.target.id.startswith("_")
        }
        for fname, s_f in s_fields.items():
            if fname not in p_fields:
                continue
            p_f = p_fields[fname]
            s_ann = normalize_ast_type(s_f.annotation)
            p_ann = normalize_ast_type(p_f.annotation)
            if s_ann and p_ann and s_ann != p_ann:
                errors.append(
                    f"{module_path}:{p_f.lineno}: error: field '{fname}' type mismatch in '{cname}': "
                    f"specification '{spec_display}' declares '{s_ann}', implementation defines '{p_ann}'"
                )

    spec_funcs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {
        n.name: n
        for n in pyi_tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not n.name.startswith("_")
    }
    py_funcs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {
        n.name: n
        for n in py_tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not n.name.startswith("_")
    }

    for fname, s_func in spec_funcs.items():
        if fname not in py_funcs:
            continue
        p_func = py_funcs[fname]

        s_ret = normalize_ast_type(s_func.returns)
        p_ret = normalize_ast_type(p_func.returns)
        if s_ret and p_ret and s_ret != p_ret:
            errors.append(
                f"{module_path}:{p_func.lineno}: error: return type mismatch in '{fname}': "
                f"specification '{spec_display}' declares '{s_ret}', implementation defines '{p_ret}'"
            )

        s_args = [a for a in s_func.args.args if a.arg not in ("self", "cls")]
        p_args = [a for a in p_func.args.args if a.arg not in ("self", "cls")]
        if len(s_args) == len(p_args):
            for sa, pa in zip(s_args, p_args):
                if sa.arg != pa.arg:
                    errors.append(
                        f"{module_path}:{p_func.lineno}: error: parameter name mismatch in '{fname}': "
                        f"specification '{spec_display}' declares '{sa.arg}', implementation defines '{pa.arg}'"
                    )
                sa_ann = normalize_ast_type(sa.annotation)
                pa_ann = normalize_ast_type(pa.annotation)
                if sa_ann and pa_ann and sa_ann != pa_ann:
                    errors.append(
                        f"{module_path}:{p_func.lineno}: error: parameter '{sa.arg}' type mismatch in '{fname}': "
                        f"specification '{spec_display}' declares '{sa_ann}', implementation defines '{pa_ann}'"
                    )

    return errors


def check_dead_code(module_path: str) -> list[str]:
    """Check for unused private helper functions and classes in library code.

    A private helper definition starting with an underscore (and not a dunder like __init__
    or __initialize__) must be referenced at least once in the module's AST; otherwise it is
    dead code.
    """
    errors: list[str] = []
    base = os.path.basename(module_path)
    if not base.endswith(".py") or base.endswith("_asm.py"):
        return errors
    if not os.path.exists(module_path):
        return errors

    try:
        with open(module_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=module_path)
    except SyntaxError:
        return errors

    private_defs: list[Tuple[str, int, str]] = []

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("_") and not (
                node.name.startswith("__") and node.name.endswith("__")
            ):
                private_defs.append((node.name, node.lineno, "function"))
        elif isinstance(node, ast.ClassDef):
            if node.name.startswith("_") and not (
                node.name.startswith("__") and node.name.endswith("__")
            ):
                private_defs.append((node.name, node.lineno, "class"))

    if not private_defs:
        return errors

    used_identifiers: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            used_identifiers.add(n.id)
        elif isinstance(n, ast.Attribute):
            used_identifiers.add(n.attr)

    for name, lineno, kind in sorted(private_defs, key=lambda x: x[1]):
        if name not in used_identifiers:
            errors.append(
                f"{module_path}:{lineno}: error: private {kind} '{name}' is defined in library code "
                f"but never referenced (dead code)"
            )

    return errors


def build_module_resolution_map(
    build_path: str,
    modules_dir: str,
    deps: Sequence[str],
) -> tuple[dict[str, str], dict[str, str], set[str]]:
    """Build resolution maps for imports in lib and test modules.

    Returns:
        (import_map, label_map, sibling_stems) where:
        - import_map maps module stem (e.g. 'dag_storage') to full Python module path
          (e.g. 'update_with_ai.parts.dag.lib.dag_storage')
        - label_map maps module stem to Bazel target label
          (e.g. '//update_with_ai/parts/dag/lib:dag_storage')
        - sibling_stems is a set of module names residing in modules_dir
    """
    import_map: dict[str, str] = {}
    label_map: dict[str, str] = {}
    sibling_stems: set[str] = set()

    # 1. Standard lifecycle & framework
    import_map["lifecycle"] = "support.lib.lifecycle"
    label_map["lifecycle"] = "//autofab_py/support/lib:lifecycle"
    import_map["framework"] = "support.lib.framework"
    label_map["framework"] = "//autofab_py/support/lib:framework"

    # 2. Local package directory (modules_dir)
    if os.path.isdir(modules_dir):
        if os.path.isabs(modules_dir):
            curr = modules_dir
            while curr and curr != os.path.dirname(curr):
                if any(
                    os.path.isfile(os.path.join(curr, marker))
                    for marker in (
                        "cleanroom.toml",
                        "pyproject.toml",
                        "cleanroom_roles.toml",
                    )
                ):
                    modules_dir = os.path.relpath(modules_dir, curr).replace("\\", "/")
                    break
                curr = os.path.dirname(curr)
        pkg_prefix = modules_dir.replace("/", ".").strip(".")
        pkg_label = modules_dir.lstrip("./").rstrip("/")
        for fname in os.listdir(modules_dir):
            if fname.endswith(".py") and fname != "__init__.py":
                stem = fname[:-3]
                sibling_stems.add(stem)
                import_map[stem] = f"{pkg_prefix}.{stem}" if pkg_prefix else stem
                label_map[stem] = f"//{pkg_label}:{stem}" if pkg_label else f":{stem}"

    # 3. Explicit deps passed from caller
    for d in deps:
        d = d.strip()
        if not d or d.endswith("_ext"):
            continue
        if d.startswith("//"):
            raw = d[2:]
            if ":" in raw:
                pkg, target = raw.split(":", 1)
            else:
                pkg = raw
                target = os.path.basename(raw)
            import_map[target] = f"{pkg.replace('/', '.')}.{target}"
            label_map[target] = d
        else:
            stem = d.split(":")[-1]
            if stem not in import_map:
                pkg_prefix = modules_dir.replace("/", ".").strip(".")
                pkg_label = modules_dir.lstrip("./").rstrip("/")
                import_map[stem] = f"{pkg_prefix}.{stem}" if pkg_prefix else stem
                label_map[stem] = f"//{pkg_label}:{stem}" if pkg_label else f":{stem}"

    # 4. Existing pyright_deps in build_path
    if os.path.isfile(build_path):
        try:
            btext = read_text(build_path)
            for m in re.finditer(r'"(//[^"]+)"', btext):
                label = m.group(1)
                raw = label[2:]
                if ":" in raw:
                    pkg, target = raw.split(":", 1)
                else:
                    pkg = raw
                    target = os.path.basename(raw)
                if target not in import_map:
                    if target == "lifecycle":
                        import_map[target] = "support.lib.lifecycle"
                    else:
                        import_map[target] = f"{pkg.replace('/', '.')}.{target}"
                    label_map[target] = label
        except OSError:
            pass

    # 5. Dynamic discovery across parts/*/lib/*.py
    parts_dirs: list[Path] = []
    curr_p = Path(modules_dir).resolve()
    while curr_p != curr_p.parent:
        if curr_p.name == "parts" and curr_p.is_dir():
            parts_dirs.append(curr_p)
            break
        if (curr_p / "parts").is_dir():
            parts_dirs.append(curr_p / "parts")
            break
        curr_p = curr_p.parent

    repo_p = Path(__file__).resolve().parent.parent.parent.parent
    if (repo_p / "parts").is_dir() and (repo_p / "parts") not in parts_dirs:
        parts_dirs.append(repo_p / "parts")
    try:
        for entry in repo_p.iterdir():
            if (
                entry.is_dir()
                and not entry.name.startswith((".", "venv", "bazel-"))
                and (entry / "parts").is_dir()
                and (entry / "parts") not in parts_dirs
            ):
                parts_dirs.append(entry / "parts")
    except OSError:
        pass

    for pdir in parts_dirs:
        pkg_pfx = "" if pdir.parent == repo_p else pdir.parent.name
        for p in pdir.glob("*/lib/*.py"):
            if p.name != "__init__.py" and p.is_file():
                stem = p.stem
                if stem not in import_map:
                    domain = p.parent.parent.name
                    if pkg_pfx:
                        import_map[stem] = f"{pkg_pfx}.parts.{domain}.lib.{stem}"
                        label_map[stem] = f"//{pkg_pfx}/parts/{domain}/lib:{stem}"
                    else:
                        import_map[stem] = f"parts.{domain}.lib.{stem}"
                        label_map[stem] = f"//parts/{domain}/lib:{stem}"

    return import_map, label_map, sibling_stems


def rewrite_test_imports(
    file_path: str,
    import_map: dict[str, str],
    dry_run: bool = False,
) -> tuple[bool, list[str]]:
    """Rewrite test module imports to use full package paths.

    Returns:
        (changed, imported_target_stems)
    """
    if not os.path.isfile(file_path):
        return False, []
    try:
        content = read_text(file_path)
        tree = ast.parse(content, filename=file_path)
    except (OSError, SyntaxError):
        return False, []

    imported_stems: list[str] = []
    replacements: list[tuple[int, str, str, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            dots = "." * node.level
            if node.module:
                target_stem: Optional[str] = None
                if node.module in import_map:
                    target_stem = node.module
                elif node.module.startswith("lib.") and node.module[4:] in import_map:
                    target_stem = node.module[4:]
                elif ".parts." in node.module:
                    last = node.module.split(".")[-1]
                    if last in import_map:
                        target_stem = last
                else:
                    last = node.module.split(".")[-1]
                    if last in import_map and node.module == import_map[last]:
                        imported_stems.append(last)

                if target_stem:
                    imported_stems.append(target_stem)
                    new_mod = import_map[target_stem]
                    old_mod = f"{dots}{node.module}"
                    if old_mod != new_mod:
                        replacements.append((node.lineno, "from", old_mod, new_mod))
            elif node.level > 0:
                for alias in node.names:
                    if alias.name in import_map:
                        imported_stems.append(alias.name)
                        new_mod = import_map[alias.name]
                        replacements.append(
                            (node.lineno, "from_rel", alias.name, new_mod)
                        )
        elif isinstance(node, ast.Import):
            for alias in node.names:
                target_stem = None
                if alias.name in import_map:
                    target_stem = alias.name
                elif alias.name.startswith("lib.") and alias.name[4:] in import_map:
                    target_stem = alias.name[4:]
                elif ".parts." in alias.name:
                    last = alias.name.split(".")[-1]
                    if last in import_map:
                        target_stem = last
                else:
                    last = alias.name.split(".")[-1]
                    if last in import_map and alias.name == import_map[last]:
                        imported_stems.append(last)

                if target_stem:
                    imported_stems.append(target_stem)
                    new_mod = import_map[target_stem]
                    if alias.name != new_mod:
                        replacements.append(
                            (node.lineno, "import", alias.name, new_mod)
                        )

    if not replacements:
        return False, imported_stems

    lines = content.splitlines(keepends=True)
    changed = False

    for lineno, kind, old_val, new_val in replacements:
        if 1 <= lineno <= len(lines):
            line = lines[lineno - 1]
            if kind == "from":
                pattern = re.compile(
                    r"^(\s*from\s+)" + re.escape(old_val) + r"(\s+import\b)"
                )
                new_line = pattern.sub(r"\g<1>" + new_val + r"\2", line)
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True
            elif kind == "from_rel":
                pattern = re.compile(
                    r"^(\s*from\s+\.\s+import\s+)" + re.escape(old_val) + r"(\b)"
                )
                new_line = pattern.sub(f"from {new_val} import {old_val}", line)
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True
            elif kind == "import":
                stem = old_val.split(".")[-1]
                pattern_as = re.compile(
                    r"^(\s*import\s+)" + re.escape(old_val) + r"(\s+as\s+\w+)"
                )
                new_line = pattern_as.sub(r"\g<1>" + new_val + r"\2", line)
                if new_line == line:
                    pattern_bare = re.compile(
                        r"^(\s*import\s+)" + re.escape(old_val) + r"(\s*(?:#.*)?$)"
                    )
                    new_line = pattern_bare.sub(
                        r"\g<1>" + new_val + f" as {stem}" + r"\2", line
                    )
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True

    if changed and not dry_run:
        write_text(file_path, "".join(lines))

    return changed, imported_stems


def rewrite_lib_imports(
    file_path: str,
    modules_dir: str,
    import_map: dict[str, str],
    sibling_stems: set[str],
) -> tuple[bool, list[str]]:
    """Rewrite library module imports to standard relative or cross-part forms.

    - Sibling modules (in sibling_stems) are rewritten to relative syntax:
      `from . import <sibling>` or `from .<sibling> import ...`
    - Lifecycle is rewritten to `from support.lib.lifecycle import ...`
    - Cross-part modules are rewritten to:
      `from update_with_ai.parts.<domain>.lib import <mod>` or
      `from update_with_ai.parts.<domain>.lib.<mod> import ...`

    Returns:
        (changed, imported_cross_part_stems)
    """
    if not os.path.isfile(file_path):
        return False, []
    try:
        content = read_text(file_path)
        tree = ast.parse(content, filename=file_path)
    except (OSError, SyntaxError):
        return False, []

    imported_cross_parts: list[str] = []
    replacements: list[tuple[int, str, str, str]] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                m = alias.name[4:] if alias.name.startswith("lib.") else alias.name
                last = alias.name.split(".")[-1]
                if last.endswith("_ext") or m.endswith("_ext"):
                    continue
                if m in sibling_stems or last in sibling_stems:
                    sib = m if m in sibling_stems else last
                    replacements.append(
                        (node.lineno, "import_sibling", alias.name, sib)
                    )
                elif m == "lifecycle" or last == "lifecycle":
                    replacements.append(
                        (
                            node.lineno,
                            "import_lifecycle",
                            alias.name,
                            "support.lib.lifecycle",
                        )
                    )
                elif ".grounding." in alias.name or alias.name.endswith(".grounding"):
                    lib_name = alias.name.replace(".grounding.", ".lib.")
                    domain_pkg = lib_name.rsplit(".", 1)[0]
                    replacements.append(
                        (
                            node.lineno,
                            "import_cross",
                            alias.name,
                            f"from {domain_pkg} import {last}",
                        )
                    )
                    imported_cross_parts.append(last)
                elif m in import_map:
                    imported_cross_parts.append(m)
                    full = import_map[m]
                    domain_pkg = full.rsplit(".", 1)[0]
                    replacements.append(
                        (
                            node.lineno,
                            "import_cross",
                            alias.name,
                            f"from {domain_pkg} import {m}",
                        )
                    )
                elif last in import_map:
                    imported_cross_parts.append(last)
                    full = import_map[last]
                    domain_pkg = full.rsplit(".", 1)[0]
                    replacements.append(
                        (
                            node.lineno,
                            "import_cross",
                            alias.name,
                            f"from {domain_pkg} import {last}",
                        )
                    )
                else:
                    if last in import_map and alias.name.startswith(
                        "update_with_ai.parts."
                    ):
                        imported_cross_parts.append(last)

        elif isinstance(node, ast.ImportFrom):
            dots = "." * node.level
            if node.level >= 1 and (
                node.module == "grounding"
                or (node.module and "grounding" in node.module)
            ):
                for alias in node.names:
                    foo = alias.name
                    if foo.endswith("_ext"):
                        continue
                    if foo in sibling_stems:
                        replacements.append(
                            (
                                node.lineno,
                                "from_rel_grounding_sibling",
                                dots + (node.module or ""),
                                foo,
                            )
                        )
                    elif foo in import_map:
                        imported_cross_parts.append(foo)
                        full = import_map[foo]
                        domain_pkg = full.rsplit(".", 1)[0]
                        replacements.append(
                            (
                                node.lineno,
                                "from_rel_cross",
                                foo,
                                f"from {domain_pkg} import {foo}",
                            )
                        )
                    else:
                        replacements.append(
                            (
                                node.lineno,
                                "from_rel_grounding_sibling",
                                dots + (node.module or ""),
                                foo,
                            )
                        )
            elif node.level == 1 and not node.module:
                for alias in node.names:
                    foo = alias.name
                    if foo.endswith("_ext"):
                        continue
                    if foo in sibling_stems:
                        pass
                    elif foo == "lifecycle":
                        replacements.append(
                            (
                                node.lineno,
                                "from_rel_lifecycle",
                                foo,
                                "support.lib.lifecycle",
                            )
                        )
                    elif foo in import_map:
                        imported_cross_parts.append(foo)
                        full = import_map[foo]
                        domain_pkg = full.rsplit(".", 1)[0]
                        replacements.append(
                            (
                                node.lineno,
                                "from_rel_cross",
                                foo,
                                f"from {domain_pkg} import {foo}",
                            )
                        )
            elif node.level == 1 and node.module:
                m = node.module
                if m.endswith("_ext"):
                    continue
                if m in sibling_stems:
                    pass
                elif m == "lifecycle":
                    replacements.append(
                        (node.lineno, "from_dot_mod", m, "support.lib.lifecycle")
                    )
                elif m in import_map:
                    imported_cross_parts.append(m)
                    full = import_map[m]
                    replacements.append((node.lineno, "from_dot_mod", m, full))
            elif node.level == 0 and node.module:
                m = node.module[4:] if node.module.startswith("lib.") else node.module
                last = node.module.split(".")[-1]
                if last.endswith("_ext") or m.endswith("_ext"):
                    continue
                if ".grounding" in node.module:
                    if node.module.endswith(".grounding"):
                        domain_pkg = node.module[: -len(".grounding")] + ".lib"
                        replacements.append(
                            (node.lineno, "from", node.module, domain_pkg)
                        )
                        for alias in node.names:
                            if not alias.name.endswith("_ext"):
                                imported_cross_parts.append(alias.name)
                    else:
                        new_mod = node.module.replace(".grounding.", ".lib.")
                        replacements.append((node.lineno, "from", node.module, new_mod))
                        last_stem = new_mod.split(".")[-1]
                        if not last_stem.endswith("_ext"):
                            imported_cross_parts.append(last_stem)
                elif m in sibling_stems or (
                    last in sibling_stems
                    and node.module.startswith("update_with_ai.parts.")
                ):
                    sib = m if m in sibling_stems else last
                    replacements.append(
                        (node.lineno, "from_abs_sibling", node.module, f".{sib}")
                    )
                elif m == "lifecycle" or last == "lifecycle":
                    if node.module != "support.lib.lifecycle":
                        replacements.append(
                            (node.lineno, "from", node.module, "support.lib.lifecycle")
                        )
                elif m in import_map:
                    imported_cross_parts.append(m)
                    full = import_map[m]
                    if node.module != full:
                        replacements.append((node.lineno, "from", node.module, full))
                elif last in import_map and node.module.startswith(
                    "update_with_ai.parts."
                ):
                    imported_cross_parts.append(last)
                    full = import_map[last]
                    replacements.append((node.lineno, "from", node.module, full))
                else:
                    if last in import_map and node.module.startswith(
                        "update_with_ai.parts."
                    ):
                        imported_cross_parts.append(last)

    if not replacements:
        return False, imported_cross_parts

    lines = content.splitlines(keepends=True)
    changed = False

    for lineno, kind, old_val, new_val in replacements:
        if 1 <= lineno <= len(lines):
            line = lines[lineno - 1]
            if kind == "from":
                pattern = re.compile(
                    r"^(\s*from\s+)" + re.escape(old_val) + r"(\s+import\b)"
                )
                new_line = pattern.sub(r"\g<1>" + new_val + r"\2", line)
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True
            elif kind == "from_abs_sibling":
                pattern = re.compile(
                    r"^(\s*from\s+)" + re.escape(old_val) + r"(\s+import\b)"
                )
                new_line = pattern.sub(r"\g<1>" + new_val + r"\2", line)
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True
            elif kind == "from_dot_mod":
                pattern = re.compile(
                    r"^(\s*)from\s+\." + re.escape(old_val) + r"(\s+import\b)"
                )
                new_line = pattern.sub(r"\g<1>from " + new_val + r"\2", line)
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True
            elif kind == "from_rel_grounding_sibling":
                pattern = re.compile(
                    r"^(\s*)from\s+"
                    + re.escape(old_val)
                    + r"\s+import\s+"
                    + re.escape(new_val)
                    + r"(\s*(?:#.*)?$)"
                )
                new_line = pattern.sub(rf"\g<1>from . import {new_val}\2", line)
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True
            elif kind == "from_rel_cross":
                pattern = re.compile(
                    r"^(\s*)from\s+\.\s+import\s+"
                    + re.escape(old_val)
                    + r"(\s*(?:#.*)?$)"
                )
                new_line = pattern.sub(r"\g<1>" + new_val + r"\2", line)
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True
            elif kind == "from_rel_lifecycle":
                pattern = re.compile(
                    r"^(\s*)from\s+\.\s+import\s+lifecycle(\s*(?:#.*)?$)"
                )
                new_line = pattern.sub(
                    r"\g<1>from support.lib import lifecycle\2", line
                )
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True
            elif kind == "import_sibling":
                pattern = re.compile(
                    r"^(\s*)import\s+" + re.escape(old_val) + r"(\s*(?:#.*)?$)"
                )
                new_line = pattern.sub(rf"\g<1>from . import {new_val}\2", line)
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True
            elif kind == "import_cross":
                pattern = re.compile(
                    r"^(\s*)import\s+"
                    + re.escape(old_val)
                    + r"(?:\s+as\s+\w+)?(\s*(?:#.*)?$)"
                )
                new_line = pattern.sub(rf"\g<1>{new_val}\2", line)
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True
            elif kind == "import_lifecycle":
                pattern = re.compile(
                    r"^(\s*)import\s+" + re.escape(old_val) + r"(\s*(?:#.*)?$)"
                )
                new_line = pattern.sub(
                    r"\g<1>from support.lib import lifecycle\2", line
                )
                if new_line != line:
                    lines[lineno - 1] = new_line
                    changed = True

    if changed:
        write_text(file_path, "".join(lines))

    return changed, imported_cross_parts


def parse_pyi_dependencies(
    pyi_path: str, pyi_deps: Optional[Sequence[str]] = None
) -> list[str]:
    """Extract declared dependency stems from a .pyi low specification and any pyi_deps.

    Collects imported module stems from the AST (excluding stdlib, framework, typing, support, lifecycle)
    and external build dependencies parsed from ## Build Dependencies.
    """
    deps: set[str] = set()
    paths = [pyi_path] if pyi_path and os.path.isfile(pyi_path) else []
    if pyi_deps:
        paths.extend([p for p in pyi_deps if os.path.isfile(p)])

    stdlib = getattr(sys, "stdlib_module_names", set())
    ignored = {"framework", "typing", "typing_extensions", "support", "lifecycle"}

    for p in paths:
        try:
            content = read_text(p)
            tree = ast.parse(content, filename=p)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        name = alias.name
                        if ".lib." in name:
                            stem = name.split(".lib.")[1].split(".")[0]
                        elif ".low." in name:
                            stem = name.split(".low.")[1].split(".")[0]
                        elif ".grounding." in name:
                            stem = name.split(".grounding.")[1].split(".")[0]
                        else:
                            stem = name.split(".")[0]
                        if (
                            stem not in stdlib
                            and stem not in ignored
                            and not stem.endswith("_ext")
                        ):
                            deps.add(stem)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        mod = node.module
                        if ".lib." in mod:
                            stem = mod.split(".lib.")[1].split(".")[0]
                        elif ".low." in mod:
                            stem = mod.split(".low.")[1].split(".")[0]
                        elif ".grounding." in mod:
                            stem = mod.split(".grounding.")[1].split(".")[0]
                        elif mod.endswith((".lib", ".low", ".grounding")):
                            for alias in node.names:
                                stem = alias.name.split(".")[0]
                                if (
                                    stem not in stdlib
                                    and stem not in ignored
                                    and not stem.endswith("_ext")
                                ):
                                    deps.add(stem)
                            continue
                        elif node.level > 0:
                            stem = mod.split(".")[0]
                        else:
                            stem = mod.split(".")[0]
                        if (
                            stem not in stdlib
                            and stem not in ignored
                            and not stem.endswith("_ext")
                        ):
                            deps.add(stem)
                    elif node.level > 0:
                        for alias in node.names:
                            stem = alias.name.split(".")[0]
                            if (
                                stem not in stdlib
                                and stem not in ignored
                                and not stem.endswith("_ext")
                            ):
                                deps.add(stem)
                elif isinstance(node, ast.ClassDef):
                    for dec in node.decorator_list:
                        tier_name = None
                        if isinstance(dec, ast.Call):
                            func = dec.func
                            is_singleton = (
                                isinstance(func, ast.Name)
                                and func.id == "singleton_type"
                            ) or (
                                isinstance(func, ast.Attribute)
                                and func.attr == "singleton_type"
                            )
                            if is_singleton and dec.args:
                                first_arg = dec.args[0]
                                if isinstance(first_arg, ast.Constant) and isinstance(
                                    first_arg.value, str
                                ):
                                    tier_name = first_arg.value
                                elif isinstance(first_arg, ast.Name):
                                    tier_name = first_arg.id
                            elif is_singleton:
                                for kw in dec.keywords:
                                    if kw.arg in ("tier", "name"):
                                        if isinstance(
                                            kw.value, ast.Constant
                                        ) and isinstance(kw.value.value, str):
                                            tier_name = kw.value.value
                                        elif isinstance(kw.value, ast.Name):
                                            tier_name = kw.value.id
                        if (
                            tier_name
                            and tier_name not in stdlib
                            and tier_name not in ignored
                            and not tier_name.endswith("_ext")
                        ):
                            deps.add(tier_name)
            for build_dep in parse_spec_build_dependencies(p):
                m = re.search(r'requirement\(["\']([^"\']+)["\']\)', build_dep)
                if m:
                    stem = m.group(1)
                elif ":" in build_dep:
                    stem = build_dep.split(":")[-1]
                elif build_dep and not build_dep.startswith("//"):
                    stem = build_dep
                else:
                    stem = ""
                if stem and not stem.endswith("_ext"):
                    deps.add(stem)
        except (OSError, SyntaxError):
            pass

    return sorted(d for d in deps if not d.endswith("_ext"))


def compute_allowed_spec_deps(
    pyi_path: Optional[str],
    stem: str,
    is_test: bool = False,
    sibling_stems: Optional[Sequence[str]] = None,
    extra_pyi_paths: Optional[Sequence[str]] = None,
    raw_deps: Optional[Sequence[str]] = None,
    max_depth: int = 0,
) -> set[str]:
    """Compute the set of allowed module stems for a lib or test module based strictly on the low-level specification.

    Derives allowed dependencies directly from the low-level specification (.pyi),
    including companion interface specifications and declared external specifications.
    """
    allowed: set[str] = set()
    if stem:
        allowed.add(stem)

    if stem.endswith("_impl"):
        iface_stem = stem[:-5]
        allowed.add(iface_stem)
    elif is_test:
        impl_stem = stem[:-5] if stem.endswith("_test") else stem
        allowed.add(impl_stem)
        if impl_stem.endswith("_impl"):
            allowed.add(impl_stem[:-5])

    # Discover and collect spec paths
    to_visit: list[str] = []
    if pyi_path and os.path.isfile(pyi_path):
        to_visit.append(pyi_path)
        pyi_dir = os.path.dirname(pyi_path)
        base_pyi = os.path.basename(pyi_path)
        if base_pyi.endswith("_impl.pyi"):
            iface_file = os.path.join(pyi_dir, base_pyi[:-9] + ".pyi")
            if os.path.isfile(iface_file):
                to_visit.append(iface_file)
        elif is_test:
            impl_stem = stem[:-5] if stem.endswith("_test") else stem
            if impl_stem.endswith("_impl"):
                iface_file = os.path.join(pyi_dir, f"{impl_stem[:-5]}.pyi")
                if os.path.isfile(iface_file):
                    to_visit.append(iface_file)

    if extra_pyi_paths:
        to_visit.extend([p for p in extra_pyi_paths if os.path.isfile(p)])

    seen_specs: set[str] = set()
    depth = 0
    while to_visit and depth <= max_depth:
        next_visit: list[str] = []
        for p in to_visit:
            norm_p = os.path.abspath(p)
            if norm_p in seen_specs:
                continue
            seen_specs.add(norm_p)

            d_list = parse_pyi_dependencies(p)
            for d in d_list:
                allowed.add(d)

            # Check for assembly CONSTITUENTS:
            try:
                content = read_text(p)
                if "CONSTITUENTS:" in content:
                    in_c = False
                    for line in content.splitlines():
                        if "CONSTITUENTS:" in line:
                            in_c = True
                        elif in_c:
                            if line.strip().startswith("- "):
                                c = line.strip()[2:].strip()
                                allowed.add(c)
                                if c.endswith("_impl"):
                                    allowed.add(c[:-5])
                                cand = find_spec_pyi(
                                    os.path.join(os.path.dirname(p), f"{c}.py"),
                                    pyi_path=os.path.join(
                                        os.path.dirname(p), f"{c}.pyi"
                                    ),
                                )
                                if cand and os.path.isfile(cand):
                                    next_visit.append(cand)
                            elif line.strip().endswith(
                                ":"
                            ) and not line.strip().startswith("-"):
                                in_c = False
            except OSError:
                pass

            if depth < max_depth:
                p_dir = os.path.dirname(p)
                for d in d_list:
                    cand = find_spec_pyi(
                        os.path.join(p_dir, f"{d}.py"),
                        pyi_path=os.path.join(p_dir, f"{d}.pyi"),
                    )
                    if cand and os.path.isfile(cand):
                        next_visit.append(cand)
        to_visit = next_visit
        depth += 1

    if is_test:
        allowed.update(["unittest", "mock", "pytest"])

    if raw_deps:
        for d in raw_deps:
            m = re.search(r'requirement\(["\']([^"\']+)["\']\)', d)
            if m:
                allowed.add(m.group(1))
            elif ":" in d:
                allowed.add(d.split(":")[-1])
            elif d and not d.startswith("//"):
                allowed.add(d)

    for d in list(allowed):
        if d.endswith("_ext"):
            allowed.add(d[:-4])

    return {d for d in allowed if not d.endswith("_ext")}


def extract_target_pyright_deps(build_path: str, rule: str, name: str) -> list[str]:
    """Extract pyright_deps from an existing target block in build_path."""
    if not os.path.isfile(build_path):
        return []
    try:
        text = read_text(build_path)
    except OSError:
        return []
    span = _find_block(text, rule, name)
    if not span:
        return []
    block = text[span[0] : span[1]]
    return _attr_list(block, "pyright_deps")


DO_NOT_EDIT_START = "# --- DO NOT EDIT: Auto-generated dependencies ---"
DO_NOT_EDIT_END = "# --- END DO NOT EDIT ---"


def find_do_not_edit_range(file_content: str) -> Optional[tuple[int, int]]:
    """Return 1-based (start_line, end_line) of the DO NOT EDIT block if present."""
    lines = file_content.splitlines()
    start = -1
    for i, line in enumerate(lines[:50]):
        if line.strip() == DO_NOT_EDIT_START:
            start = i + 1
            break
    if start == -1:
        return None
    for j in range(start, min(start + 50, len(lines) + 1)):
        if lines[j - 1].strip() == DO_NOT_EDIT_END:
            return (start, j)
    return None


def format_dependency_header(deps: Sequence[str]) -> str:
    """Format the dependency premise comment line."""
    clean_deps: set[str] = set()
    for d in deps:
        if not d or d == "(none)":
            continue
        m = re.search(r'requirement\(["\']([^"\']+)["\']\)', d)
        if m:
            clean_deps.add(m.group(1))
        elif ":" in d:
            clean_deps.add(d.split(":")[-1])
        elif "/" in d:
            clean_deps.add(d.split("/")[-1])
        else:
            clean_deps.add(d)
    body = ", ".join(sorted(clean_deps)) if clean_deps else "(none)"
    return f"# Dependencies: {body}\n"


def format_dependency_block(
    expected_deps: Sequence[str],
    import_map: Optional[dict[str, str]] = None,
    sibling_stems: Optional[set[str]] = None,
    has_lifecycle: bool = False,
) -> str:
    """Format the auto-generated dependency block.

    Includes DO_NOT_EDIT_START, lifecycle imports if applicable, sibling imports,
    cross-package imports, and DO_NOT_EDIT_END.
    """
    clean_deps: set[str] = set()
    for d in expected_deps:
        if not d or d == "(none)":
            continue
        m = re.search(r'requirement\(["\']([^"\']+)["\']\)', d)
        if m:
            clean = m.group(1)
        elif ":" in d:
            clean = d.split(":")[-1]
        elif "/" in d:
            clean = d.split("/")[-1]
        else:
            clean = d
        if not clean.endswith("_ext"):
            clean_deps.add(clean)

    lines = [
        DO_NOT_EDIT_START,
    ]

    include_lifecycle = has_lifecycle or "lifecycle" in clean_deps
    if include_lifecycle:
        lines.append(
            "from support.lib.lifecycle import LifecycleRegistry, Singleton, get_default_registry, get_singleton"
        )

    siblings = sibling_stems or set()
    imap = import_map or {}

    for dep in sorted(clean_deps):
        if dep == "lifecycle" or dep.endswith("_ext"):
            continue
        if dep in siblings:
            lines.append(f"from . import {dep}")
        elif dep in imap:
            full_path = imap[dep]
            if full_path == "support.lib.lifecycle":
                continue
            lines.append(f"import {full_path} as {dep}")
        elif import_map is not None:
            lines.append(f"import {dep}")

    lines.append(DO_NOT_EDIT_END)
    return "\n".join(lines) + "\n"


def parse_dependency_header(file_content: str) -> Optional[list[str]]:
    """Parse allowable dependency aliases from a DO NOT EDIT block or legacy # Dependencies: line."""
    lines = file_content.splitlines()[:50]
    in_block = False
    deps: list[str] = []
    found = False
    for line in lines:
        s = line.strip()
        if s == DO_NOT_EDIT_START:
            in_block = True
            found = True
            continue
        if in_block:
            if s == DO_NOT_EDIT_END:
                break
            m_dep = re.match(r"^#\s*Dependencies:\s*(.*)$", s)
            if m_dep:
                raw = m_dep.group(1).strip()
                if raw and raw.lower() != "(none)":
                    items = [d.strip() for d in raw.split(",") if d.strip()]
                    deps.extend(
                        [
                            d
                            for d in items
                            if not (d.startswith("<") and d.endswith(">"))
                        ]
                    )
                continue
            m_rel = re.match(r"^from\s+\.\s+import\s+([a-zA-Z0-9_]+)", s)
            if m_rel:
                deps.append(m_rel.group(1))
                continue
            m_as = re.match(r"^import\s+\S+\s+as\s+([a-zA-Z0-9_]+)", s)
            if m_as:
                deps.append(m_as.group(1))
                continue
            m_imp = re.match(r"^import\s+([a-zA-Z0-9_]+)", s)
            if m_imp:
                deps.append(m_imp.group(1))
                continue
        else:
            m = re.match(r"^#\s*Dependencies:\s*(.*)$", s)
            if m:
                raw = m.group(1).strip()
                if not raw or raw.lower() == "(none)":
                    return []
                items = [d.strip() for d in raw.split(",") if d.strip()]
                return [d for d in items if not (d.startswith("<") and d.endswith(">"))]
    return deps if found else None


def strip_dependency_header(file_path: str) -> bool:
    """Remove any legacy '# Dependencies: ...' comment line from the file."""
    if not os.path.isfile(file_path):
        return False
    try:
        content = read_text(file_path)
    except OSError:
        return False
    lines = content.splitlines(keepends=True)
    header_idx = -1
    for i, line in enumerate(lines[:20]):
        if re.match(r"^#\s*Dependencies:\s*", line):
            header_idx = i
            break
    if header_idx != -1:
        lines.pop(header_idx)
        write_text(file_path, "".join(lines))
        return True
    return False


def _clean_ext_import_line(line: str) -> Optional[str]:
    """If line imports an _ext module, clean it. Return None if line should be dropped completely."""
    s = line.strip()
    if not (s.startswith("import ") or s.startswith("from ")):
        return line
    if not re.search(r"\b\w+_ext\b", s):
        return line
    m = re.match(r"^(\s*from\s+\S+\s+import\s+)(.+?)(\s*(?:#.*)?)$", line)
    if m:
        prefix, imported_names, suffix = m.group(1), m.group(2), m.group(3)
        names = [n.strip() for n in imported_names.split(",") if n.strip()]
        valid_names = [n for n in names if not re.search(r"\b\w+_ext\b", n)]
        if not valid_names:
            return None
        return f"{prefix}{', '.join(valid_names)}{suffix}\n"
    m2 = re.match(r"^(\s*import\s+)(.+?)(\s*(?:#.*)?)$", line)
    if m2:
        prefix, imported_names, suffix = m2.group(1), m2.group(2), m2.group(3)
        names = [n.strip() for n in imported_names.split(",") if n.strip()]
        valid_names = [n for n in names if not re.search(r"\b\w+_ext\b", n)]
        if not valid_names:
            return None
        return f"{prefix}{', '.join(valid_names)}{suffix}\n"
    return None


def strip_do_not_edit_markers(file_path: str) -> bool:
    """Remove DO NOT EDIT block markers, legacy dependency headers, and invalid _ext imports from file_path."""
    if not os.path.isfile(file_path):
        return False
    try:
        content = read_text(file_path)
    except OSError:
        return False
    lines = content.splitlines(keepends=True)
    new_lines = []
    changed = False
    for line in lines:
        s = line.strip()
        if s == DO_NOT_EDIT_START or s == DO_NOT_EDIT_END:
            changed = True
            continue
        if re.match(r"^#\s*Dependencies:\s*", s):
            changed = True
            continue
        if re.search(r"\b\w+_ext\b", s) and (
            s.startswith("import ") or s.startswith("from ")
        ):
            cleaned = _clean_ext_import_line(line)
            if cleaned is None:
                changed = True
                continue
            elif cleaned != line:
                changed = True
                new_lines.append(cleaned)
                continue
        new_lines.append(line)
    if changed:
        write_text(file_path, "".join(new_lines))
        return True
    return False


AUTO_INIT_START = "# --- CLEANROOM AUTO-GENERATED: DO NOT EDIT ---"
AUTO_INIT_END = "# --- END CLEANROOM AUTO-GENERATED ---"


def maintain_impl_lifecycle(module_path: str, spec_file: Optional[str] = None) -> bool:
    """Maintains the auto-generated __initialize__ lifecycle registration block for implementation modules.

    1. Checks if module_path is an implementation module (*_impl.py) and exists.
    2. Identifies all Singleton classes defined in the module.
    3. If no singletons exist, removes any existing __initialize__ block and auto-generated markers.
    4. If singletons exist, generates or updates the delimited __initialize__ block with exact keys and tier.
    5. Returns True if the file content was modified, False otherwise.
    """
    if not module_path.endswith("_impl.py") or not os.path.isfile(module_path):
        return False

    try:
        content = read_text(module_path)
        tree = ast.parse(content, filename=module_path)
    except (OSError, SyntaxError):
        return False

    singleton_nodes: list[ast.ClassDef] = []
    existing_regs: dict[str, tuple[list[str], str]] = {}
    for node in tree.body:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "__initialize__"
        ):
            for call in ast.walk(node):
                if (
                    isinstance(call, ast.Call)
                    and getattr(call.func, "attr", "") == "register_singleton"
                ):
                    if call.args:
                        cls_name = ast.unparse(call.args[0])
                        keys_kw = [k.value for k in call.keywords if k.arg == "keys"]
                        tier_kw = [k.value for k in call.keywords if k.arg == "tier"]
                        ex_keys = (
                            [ast.unparse(e) for e in keys_kw[0].elts]
                            if keys_kw and isinstance(keys_kw[0], (ast.List, ast.Tuple))
                            else []
                        )
                        ex_tier = ast.unparse(tier_kw[0]) if tier_kw else ""
                        existing_regs[cls_name] = (ex_keys, ex_tier)

    singleton_nodes: list[ast.ClassDef] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            has_tier = any(
                (
                    isinstance(item, ast.Assign)
                    and any(getattr(t, "id", "") == "tier" for t in item.targets)
                )
                or (
                    isinstance(item, ast.AnnAssign)
                    and getattr(item.target, "id", "") == "tier"
                )
                for item in node.body
            )
            is_singleton = (
                any(
                    ast.unparse(b) in ("Singleton", "lifecycle.Singleton")
                    for b in node.bases
                )
                or has_tier
                or node.name in existing_regs
            )
            if is_singleton:
                singleton_nodes.append(node)

    spec_bases_by_cls: dict[str, list[str]] = {}
    if spec_file and os.path.isfile(spec_file):
        try:
            spec_tree = ast.parse(read_text(spec_file), filename=spec_file)
            for node in spec_tree.body:
                if isinstance(node, ast.ClassDef):
                    s_bases = [
                        ast.unparse(b)
                        for b in node.bases
                        if not ast.unparse(b).startswith(
                            ("InTier", "Singleton[", "lifecycle.Singleton[")
                        )
                        and ast.unparse(b)
                        not in (
                            "Singleton",
                            "lifecycle.Singleton",
                            "object",
                            "Protocol",
                        )
                    ]
                    spec_bases_by_cls[node.name] = s_bases
        except Exception:
            pass

    new_content = content
    if AUTO_INIT_START in new_content and AUTO_INIT_END in new_content:
        start_idx = new_content.find(AUTO_INIT_START)
        end_idx = new_content.find(AUTO_INIT_END) + len(AUTO_INIT_END)
        new_content = (
            new_content[:start_idx].rstrip() + "\n" + new_content[end_idx:].lstrip()
        )

    try:
        cur_tree = ast.parse(new_content, filename=module_path)
    except SyntaxError:
        return False

    init_nodes = [
        n
        for n in cur_tree.body
        if (
            isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            and n.name == "__initialize__"
        )
        or (
            isinstance(n, ast.Assign)
            and any(getattr(t, "id", "") == "_initialize_" for t in n.targets)
        )
        or (
            isinstance(n, ast.Expr)
            and isinstance(n.value, ast.Call)
            and (
                (isinstance(n.value.func, ast.Name) and n.value.func.id in ("__initialize__", "_initialize_"))
                or (isinstance(n.value.func, ast.Attribute) and n.value.func.attr in ("__initialize__", "_initialize_"))
            )
        )
    ]
    if init_nodes:
        lines = new_content.splitlines(keepends=True)
        min_line = min(n.lineno for n in init_nodes)
        end_linenos = [n.end_lineno for n in init_nodes if n.end_lineno is not None]
        max_line = max(end_linenos) if end_linenos else min_line
        kept_lines = lines[: min_line - 1]
        after_lines = lines[max_line:]
        new_content = "".join(kept_lines).rstrip() + "\n"
        if any(l.strip() for l in after_lines):
            new_content += "".join(after_lines).rstrip() + "\n"

    has_singleton_dec = any(
        isinstance(node, ast.ClassDef)
        and any(
            (isinstance(d, ast.Name) and d.id in ("singleton", "singleton_type"))
            or (isinstance(d, ast.Attribute) and d.attr in ("singleton", "singleton_type"))
            or (
                isinstance(d, ast.Call)
                and (
                    (isinstance(d.func, ast.Name) and d.func.id in ("singleton", "singleton_type"))
                    or (isinstance(d.func, ast.Attribute) and d.func.attr in ("singleton", "singleton_type"))
                )
            )
            for d in node.decorator_list
        )
        for node in singleton_nodes
    )

    if not singleton_nodes or has_singleton_dec:
        new_content = new_content.rstrip() + "\n"
        if new_content != content:
            write_text(module_path, new_content)
            return True
        return False

    singleton_entries: list[tuple[str, list[str], str]] = []
    for node in singleton_nodes:
        cls_name = node.name
        raw_bases = [
            ast.unparse(b)
            for b in node.bases
            if not ast.unparse(b).startswith(
                ("InTier", "Singleton[", "lifecycle.Singleton[")
            )
            and ast.unparse(b)
            not in ("Singleton", "lifecycle.Singleton", "object", "Protocol")
        ]
        candidate_bases = spec_bases_by_cls.get(cls_name, raw_bases)
        computed_keys = [cls_name] + [b for b in candidate_bases if b != cls_name]
        for b in raw_bases:
            if b != cls_name and b not in computed_keys:
                computed_keys.append(b)

        if cls_name in existing_regs:
            ex_keys, ex_tier = existing_regs[cls_name]
            final_keys = list(ex_keys)
            for k in computed_keys:
                if k not in final_keys:
                    final_keys.append(k)
            tier_val = ex_tier if ex_tier else f"{cls_name}.tier"
        else:
            final_keys = computed_keys
            tier_val = f"{cls_name}.tier"

        singleton_entries.append((cls_name, final_keys, tier_val))

    has_opt = False
    has_lc_reg = False
    has_get_default = False
    for n in cur_tree.body:
        if isinstance(n, ast.ImportFrom):
            if n.module == "typing" and any(a.name == "Optional" for a in n.names):
                has_opt = True
            elif n.module in ("support.lib.lifecycle", "lifecycle"):
                if any(a.name == "LifecycleRegistry" for a in n.names):
                    has_lc_reg = True
                if any(a.name == "get_default_registry" for a in n.names):
                    has_get_default = True

    import_lines_to_add: list[str] = []
    if not has_opt:
        import_lines_to_add.append("from typing import Optional\n")
    missing_lc = []
    if not has_lc_reg:
        missing_lc.append("LifecycleRegistry")
    if not has_get_default:
        missing_lc.append("get_default_registry")
    if missing_lc:
        import_lines_to_add.append(
            f"from support.lib.lifecycle import {', '.join(missing_lc)}\n"
        )

    if import_lines_to_add:
        c_lines = new_content.splitlines(keepends=True)
        ins_idx = 0
        for idx, line in enumerate(c_lines):
            if line.startswith("from __future__"):
                ins_idx = idx + 1
            elif ins_idx > 0 and (line.startswith("#") or line.strip() == ""):
                ins_idx = idx + 1
            elif ins_idx > 0:
                break
        for imp in reversed(import_lines_to_add):
            c_lines.insert(ins_idx, imp)
        new_content = "".join(c_lines)

    block_lines = [
        "",
        "",
        AUTO_INIT_START,
        "def __initialize__(registry: Optional[LifecycleRegistry] = None) -> None:",
        '    """Registers constituent singletons into the lifecycle registry."""',
        "    reg = get_default_registry() if registry is None else registry",
    ]
    for cls_name, keys, tier in singleton_entries:
        keys_str = ", ".join(keys)
        block_lines.append("    reg.register_singleton(")
        block_lines.append(f"        {cls_name},")
        block_lines.append(f"        keys=[{keys_str}],")
        block_lines.append(f"        tier={tier},")
        block_lines.append("    )")
    block_lines.append("")
    block_lines.append("")
    block_lines.append("_initialize_ = __initialize__")
    block_lines.append(AUTO_INIT_END)
    block_lines.append("")

    final_content = new_content.rstrip() + "\n" + "\n".join(block_lines)

    if final_content != content:
        write_text(module_path, final_content)
        return True
    return False


def ensure_dependency_header(
    file_path: str,
    expected_deps: Sequence[str],
    import_map: Optional[dict[str, str]] = None,
    sibling_stems: Optional[set[str]] = None,
) -> bool:
    """Ensure that the file begins with an up-to-date auto-generated dependency block.

    Replaces existing block or single-line '# Dependencies: ...' header, or inserts at line 1.
    Preserves any leading 'from __future__ import annotations' or shebang '#!' before the block.
    Returns True if the file content changed.
    """
    if not os.path.isfile(file_path):
        return False
    try:
        content = read_text(file_path)
    except OSError:
        return False

    has_lifecycle = (
        "lifecycle" in expected_deps
        or "support.lib.lifecycle" in content
        or re.search(
            r"\b(LifecycleRegistry|Singleton|get_singleton|get_default_registry)\b",
            content,
        )
        is not None
    )

    new_block = format_dependency_block(
        expected_deps,
        import_map=import_map,
        sibling_stems=sibling_stems,
        has_lifecycle=has_lifecycle,
    )

    lines = content.splitlines(keepends=True)

    dne_range = find_do_not_edit_range(content)
    if dne_range is not None:
        start_0 = dne_range[0] - 1
        end_0 = dne_range[1] - 1
        current_block = "".join(lines[start_0 : end_0 + 1])
        if current_block.rstrip() == new_block.rstrip():
            return False
        lines[start_0 : end_0 + 1] = [new_block]
        write_text(file_path, "".join(lines))
        return True

    header_idx = -1
    for i, line in enumerate(lines[:20]):
        if re.match(r"^#\s*Dependencies:\s*", line):
            header_idx = i
            break

    if header_idx != -1:
        future_idx = -1
        for i, line in enumerate(lines[:20]):
            if line.strip().startswith("from __future__ import annotations"):
                future_idx = i
                break
        if future_idx != -1 and future_idx > header_idx:
            future_line = lines.pop(future_idx)
            lines[header_idx] = future_line + new_block
        else:
            lines[header_idx] = new_block
        write_text(file_path, "".join(lines))
        return True

    insert_idx = 0
    if lines and lines[0].startswith("#!"):
        insert_idx = 1
    for i in range(insert_idx, min(insert_idx + 10, len(lines))):
        if lines[i].strip().startswith("from __future__ import annotations"):
            insert_idx = i + 1
            break
    lines.insert(insert_idx, new_block)
    write_text(file_path, "".join(lines))
    return True


def extract_imported_stems(file_path: str) -> list[tuple[int, str]]:
    """Extract all (lineno, stem) of imported modules in a file."""
    if not os.path.isfile(file_path):
        return []
    try:
        content = read_text(file_path)
        tree = ast.parse(content, filename=file_path)
    except (OSError, SyntaxError):
        return []

    results: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name
                if "support" in name.split("."):
                    continue
                if ".lib." in name:
                    stem = name.split(".lib.")[1].split(".")[0]
                elif ".low." in name:
                    stem = name.split(".low.")[1].split(".")[0]
                elif ".grounding." in name:
                    stem = name.split(".grounding.")[1].split(".")[0]
                elif ".tests." in name:
                    stem = name.split(".tests.")[1].split(".")[0]
                elif name.startswith("lib."):
                    stem = name.split(".")[1]
                elif name.startswith("tests."):
                    stem = name.split(".")[1]
                else:
                    stem = name.split(".")[0]
                results.append((node.lineno, stem))
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mod = node.module
                if "support" in mod.split("."):
                    continue
                if mod in ("lib", "tests", "low", "grounding") or mod.endswith(
                    (".lib", ".tests", ".low", ".grounding")
                ):
                    for alias in node.names:
                        results.append((node.lineno, alias.name))
                elif ".lib." in mod:
                    stem = mod.split(".lib.")[1].split(".")[0]
                    results.append((node.lineno, stem))
                elif ".low." in mod:
                    stem = mod.split(".low.")[1].split(".")[0]
                    results.append((node.lineno, stem))
                elif ".grounding." in mod:
                    stem = mod.split(".grounding.")[1].split(".")[0]
                    results.append((node.lineno, stem))
                elif ".tests." in mod:
                    stem = mod.split(".tests.")[1].split(".")[0]
                    results.append((node.lineno, stem))
                elif mod.startswith("lib."):
                    stem = mod.split(".")[1]
                    results.append((node.lineno, stem))
                elif mod.startswith("tests."):
                    stem = mod.split(".")[1]
                    results.append((node.lineno, stem))
                elif node.level > 0:
                    results.append((node.lineno, mod.split(".")[0]))
                else:
                    results.append((node.lineno, mod.split(".")[0]))
            elif node.level > 0:
                for alias in node.names:
                    results.append((node.lineno, alias.name))
    return results


def check_undeclared_imports(
    file_path: str,
    allowed_deps: Sequence[str],
    extra_allowed: Optional[Sequence[str]] = None,
    lib_pkg: Optional[str] = None,
) -> list[str]:
    """Check that all imported modules in file_path are in allowed_deps (or stdlib/framework).

    Returns error diagnostics citing undeclared dependencies and listing allowed dependencies.
    """
    errors: list[str] = []
    allowed_set = set(allowed_deps) | set(extra_allowed or [])
    # Also add base stems for any _ext entries
    for d in list(allowed_set):
        if d.endswith("_ext"):
            allowed_set.add(d[:-4])
    allowed_set = {d for d in allowed_set if not d.endswith("_ext")}

    stdlib = getattr(sys, "stdlib_module_names", set()) | {
        "framework",
        "typing_extensions",
        "pytest",
    }

    cand_lib = lib_pkg
    if not cand_lib:
        sibling = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(file_path))), "lib"
        )
        if os.path.isdir(sibling):
            cand_lib = sibling

    imported = extract_imported_stems(file_path)
    seen_errors: set[str] = set()
    allowed_display = ", ".join(sorted(allowed_set)) if allowed_set else "(none)"

    for lineno, stem in imported:
        if (
            stem in allowed_set
            or stem in stdlib
            or stem == "support"
            or stem.startswith("support.")
            or stem == "lifecycle"
            or stem in ("lib", "tests")
        ):
            continue
        if cand_lib and (
            os.path.isfile(os.path.join(cand_lib, f"{stem}.py"))
            or os.path.isdir(os.path.join(cand_lib, stem))
        ):
            continue
        err_key = f"{lineno}:{stem}"
        if err_key not in seen_errors:
            seen_errors.add(err_key)
            errors.append(
                f"{file_path}:{lineno}: error: undeclared dependency '{stem}'. Allowed dependencies: {allowed_display}"
            )

    return errors


class DerivedLibInfo(NamedTuple):
    expected_deps: list[str]
    allowed_deps: set[str]
    target_deps: list[str]
    uses_lifecycle: bool
    ext_stems: set[str]


class DerivedTestInfo(NamedTuple):
    expected_deps: list[str]
    allowed_deps: set[str]
    target_deps: list[str]
    uses_lifecycle: bool


def find_ext_spec_paths(
    ext_stems: Sequence[str],
    search_base_dir: str,
    workspace_root: Optional[str] = None,
) -> list[str]:
    """Find grounding spec paths for external dependency stems."""
    ws = workspace_root or find_workspace_root(search_base_dir)
    pyi_paths: list[str] = []
    for stem_d in ext_stems:
        spec_file = f"{stem_d}.pyi"
        found = False
        candidates = [
            os.path.join(search_base_dir, "..", "low", spec_file),
            os.path.join(search_base_dir, "..", "grounding", spec_file),
            os.path.join(search_base_dir, "..", "specs", "grounding", spec_file),
            os.path.join(ws, "update_with_ai/specs/grounding", spec_file),
            os.path.join(ws, "specs/grounding", spec_file),
        ]
        for cand in candidates:
            if os.path.isfile(cand):
                pyi_paths.append(os.path.abspath(cand))
                found = True
                break
        if not found:
            for cand in Path(ws).glob(f"*/parts/*/low/{spec_file}"):
                pyi_paths.append(str(cand.resolve()))
                found = True
                break
        if not found:
            for cand in Path(ws).glob(f"*/parts/*/grounding/{spec_file}"):
                pyi_paths.append(str(cand.resolve()))
                found = True
                break
        if not found:
            for cand in Path(ws).glob(f"parts/*/low/{spec_file}"):
                pyi_paths.append(str(cand.resolve()))
                found = True
                break
        if not found:
            for cand in Path(ws).glob(f"parts/*/grounding/{spec_file}"):
                pyi_paths.append(str(cand.resolve()))
                break
    return pyi_paths


def parse_part_units(pkg_build_path: str) -> dict[str, list[str]]:
    """Extract units defined via update_python_with_ai in the part BUILD.bazel."""
    if not os.path.isfile(pkg_build_path):
        return {}
    try:
        content = read_text(pkg_build_path)
        tree = ast.parse(content, filename=pkg_build_path)
    except (OSError, SyntaxError):
        return {}

    units: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            func_name = call.func.id if isinstance(call.func, ast.Name) else ""
            if func_name == "update_python_with_ai":
                name: Optional[str] = None
                deps: list[str] = []
                for kw in call.keywords:
                    if kw.arg == "name" and isinstance(kw.value, ast.Constant):
                        name = str(kw.value.value)
                    elif kw.arg in ("module_deps", "unit_deps") and isinstance(
                        kw.value, (ast.List, ast.Tuple)
                    ):
                        for elt in kw.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(
                                elt.value, str
                            ):
                                deps.append(elt.value)
                if (
                    name is None
                    and call.args
                    and isinstance(call.args[0], ast.Constant)
                ):
                    name = str(call.args[0].value)
                if name:
                    units[name] = deps
    return units


def parse_targets_by_rule(build_path: str, rule_name: str) -> dict[str, list[str]]:
    """Parse targets of a specific rule from a BUILD file, returning name -> pyright_deps."""
    if not os.path.isfile(build_path):
        return {}
    try:
        content = read_text(build_path)
        tree = ast.parse(content, filename=build_path)
    except (OSError, SyntaxError):
        return {}

    targets: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            func_name = call.func.id if isinstance(call.func, ast.Name) else ""
            if func_name == rule_name:
                name: Optional[str] = None
                deps: list[str] = []
                for kw in call.keywords:
                    if kw.arg == "name" and isinstance(kw.value, ast.Constant):
                        name = str(kw.value.value)
                    elif kw.arg == "pyright_deps" and isinstance(
                        kw.value, (ast.List, ast.Tuple)
                    ):
                        for elt in kw.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(
                                elt.value, str
                            ):
                                deps.append(elt.value)
                if name:
                    targets[name] = deps
    return targets


def compute_lib_derived_info(
    parent_build_file: str,
    stem: str,
    package: str = "",
    mod_path: str = "",
    pyi_path: str = "",
    mod_content: str = "",
    pyi_content: str = "",
    workspace_root: Optional[str] = None,
) -> Optional[DerivedLibInfo]:
    """Computes derived library dependencies and allowed dependencies from parent BUILD.bazel."""
    parent_pkg = package_of(parent_build_file)
    pkg_deps = parse_package_build_dependencies(
        parent_build_file,
        stem,
        resolve_cross_package=False,
        workspace_root=workspace_root,
    )
    if pkg_deps is None:
        return None

    part_dir = os.path.dirname(os.path.abspath(parent_build_file))
    if not pyi_path:
        cand_grounding = os.path.join(part_dir, "grounding", f"{stem}.pyi")
        cand_low = os.path.join(part_dir, "low", f"{stem}.pyi")
        if os.path.isfile(cand_grounding):
            pyi_path = cand_grounding
        elif os.path.isfile(cand_low):
            pyi_path = cand_low

    if not mod_path:
        cand_mod = os.path.join(part_dir, "lib", f"{stem}.py")
        if os.path.isfile(cand_mod):
            mod_path = cand_mod

    if not mod_content and mod_path and os.path.isfile(mod_path):
        mod_content = read_text(mod_path)
    if not pyi_content and pyi_path and os.path.isfile(pyi_path):
        pyi_content = read_text(pyi_path)

    uses_lifecycle = (
        "support.lib.lifecycle" in mod_content
        or re.search(
            r"\b(LifecycleRegistry|LifecycleTier|Singleton|get_singleton|get_default_registry)\b",
            mod_content,
        )
        is not None
        or stem.endswith("_impl")
        or "@singleton_type" in pyi_content
        or "LifecycleTier" in pyi_content
    )

    ext_stems: set[str] = set()
    lib_deps: list[str] = []
    allowed_deps: set[str] = set()

    for d in pkg_deps:
        stem_d = d.split(":")[-1]
        if stem_d.endswith("_ext"):
            ext_stems.add(stem_d)
            continue
        if d.startswith("//"):
            raw = d[2:]
            p_part, t_part = (
                raw.split(":", 1) if ":" in raw else (raw, os.path.basename(raw))
            )
            if p_part == parent_pkg:
                lib_label = f":{t_part}"
            else:
                p_lib = p_part if p_part.endswith("/lib") else f"{p_part}/lib"
                lib_label = f"//{p_lib}:{t_part}"
            lib_deps.append(lib_label)
            allowed_deps.add(t_part)
        elif d.startswith(":"):
            t_part = d[1:]
            lib_deps.append(f":{t_part}")
            allowed_deps.add(t_part)
        else:
            lib_deps.append(f":{d}")
            allowed_deps.add(d)

    framework_label = "//autofab_py/support/lib:framework"
    if framework_label not in lib_deps:
        lib_deps.append(framework_label)
    allowed_deps.add("framework")

    lifecycle_label = "//autofab_py/support/lib:lifecycle"
    if lifecycle_label not in lib_deps:
        lib_deps.append(lifecycle_label)
    allowed_deps.add("lifecycle")

    # Canonicalize per ensure_target
    want_list = []
    for d in lib_deps:
        if d.startswith("//"):
            if package and d.startswith("//" + package + ":"):
                want_list.append(":" + d.split(":")[-1])
            else:
                want_list.append(d)
        elif d.startswith(":"):
            want_list.append(d)
        else:
            want_list.append(":" + d)
    expected_deps = sorted(set(want_list), key=_dep_sort_key)

    search_base = os.path.join(part_dir, "lib")
    ext_pyi_paths = find_ext_spec_paths(
        sorted(ext_stems), search_base, workspace_root=workspace_root
    )
    all_pyi_paths = (
        [pyi_path] if pyi_path and os.path.isfile(pyi_path) else []
    ) + ext_pyi_paths

    target_deps: list[str] = []
    for p in all_pyi_paths:
        for dep_expr in parse_spec_build_dependencies(p):
            if dep_expr not in target_deps:
                target_deps.append(dep_expr)

    if pyi_path and os.path.isfile(pyi_path) and not stem.endswith("_asm"):
        pyi_deps = set(parse_pyi_dependencies(pyi_path, ext_pyi_paths))
        # allowed_deps must correspond to what is declared in low (*.pyi)
        allowed_deps = (allowed_deps & pyi_deps) | {stem}
        allowed_deps.add("framework")
        allowed_deps.add("lifecycle")
    elif pyi_path and os.path.isfile(pyi_path):
        for d in parse_pyi_dependencies(pyi_path, ext_pyi_paths):
            allowed_deps.add(d)
    elif ext_pyi_paths:
        for d in parse_pyi_dependencies("", ext_pyi_paths):
            allowed_deps.add(d)

    return DerivedLibInfo(
        expected_deps=expected_deps,
        allowed_deps=allowed_deps,
        target_deps=target_deps,
        uses_lifecycle=uses_lifecycle,
        ext_stems=ext_stems,
    )


def compute_expected_lib_deps(
    parent_build_file: str,
    stem: str,
    package: str,
    mod_content: str = "",
    pyi_content: str = "",
    workspace_root: Optional[str] = None,
) -> Optional[list[str]]:
    """Computes expected pyright_deps for a lib target derived from parent BUILD.bazel."""
    info = compute_lib_derived_info(
        parent_build_file=parent_build_file,
        stem=stem,
        package=package,
        mod_content=mod_content,
        pyi_content=pyi_content,
        workspace_root=workspace_root,
    )
    return info.expected_deps if info else None


def compute_test_derived_info(
    parent_build_file: str,
    test_name: str,
    build_file: str = "",
    lib_pkg: Optional[str] = None,
    mod_path: Optional[str] = None,
    pyi_path: Optional[str] = None,
    mod_content: str = "",
    pyi_content: str = "",
    workspace_root: Optional[str] = None,
    rewrite_imports: bool = False,
) -> Optional[DerivedTestInfo]:
    """Computes derived test dependencies, allowed dependencies, and spec build dependencies."""
    parent_pkg = package_of(parent_build_file)
    if not lib_pkg:
        lib_pkg = f"{parent_pkg}/lib" if parent_pkg else "lib"
    impl_stem = test_name[:-5] if test_name.endswith("_test") else test_name

    pkg_deps = parse_package_build_dependencies(
        parent_build_file,
        impl_stem,
        resolve_cross_package=True,
        workspace_root=workspace_root,
    )
    if pkg_deps is None:
        return None

    part_dir = os.path.dirname(os.path.abspath(parent_build_file))
    test_dir = (
        os.path.dirname(os.path.abspath(build_file))
        if build_file
        else os.path.join(part_dir, "tests")
    )
    if not build_file:
        build_file = os.path.join(test_dir, "BUILD.bazel")

    if not mod_path:
        cand_mod = os.path.join(test_dir, f"{impl_stem}_test.py")
        mod_path = cand_mod if os.path.isfile(cand_mod) else ""

    if not pyi_path:
        cand_g = os.path.join(part_dir, "grounding", f"{impl_stem}.pyi")
        cand_low = os.path.join(part_dir, "low", f"{impl_stem}.pyi")
        if os.path.isfile(cand_g):
            pyi_path = cand_g
        elif os.path.isfile(cand_low):
            pyi_path = cand_low

    if not mod_content and mod_path and os.path.isfile(mod_path):
        mod_content = read_text(mod_path)
    if not pyi_content and pyi_path and os.path.isfile(pyi_path):
        pyi_content = read_text(pyi_path)

    uses_lifecycle = (
        "support.lib.lifecycle" in mod_content
        or re.search(
            r"\b(LifecycleRegistry|Singleton|get_singleton|get_default_registry|enter_phase)\b",
            mod_content,
        )
        is not None
        or "@singleton_type" in pyi_content
    )

    reachable_map: dict[str, str] = {}
    direct_deps_list: list[str] = []

    for label in pkg_deps:
        raw = label[2:] if label.startswith("//") else label
        p_part, t_part = (
            raw.split(":", 1) if ":" in raw else (raw, os.path.basename(raw))
        )
        if t_part.endswith("_ext"):
            continue
        if p_part == parent_pkg:
            lib_label = f"//{lib_pkg}:{t_part}"
        else:
            p_lib = p_part if p_part.endswith("/lib") else f"{p_part}/lib"
            lib_label = f"//{p_lib}:{t_part}"
        reachable_map[t_part] = lib_label

    target_targets = _parse_build_targets(parent_build_file)
    units = parse_part_units(parent_build_file)

    target_under_test = f"//{lib_pkg}:{impl_stem}"
    reachable_map[impl_stem] = target_under_test
    direct_deps_list.append(target_under_test)
    if impl_stem.endswith("_impl"):
        iface_stem = impl_stem[:-5]
        if iface_stem in units or iface_stem in target_targets:
            iface_target = f"//{lib_pkg}:{iface_stem}"
            reachable_map[iface_stem] = iface_target
            direct_deps_list.append(iface_target)

    allowed_deps: set[str] = {d for d in reachable_map.keys() if not d.endswith("_ext")}
    allowed_deps.add("framework")
    allowed_deps.add("lifecycle")
    if pyi_path and os.path.isfile(pyi_path):
        for d in parse_pyi_dependencies(pyi_path):
            if not d.endswith("_ext"):
                allowed_deps.add(d)

    for d in target_targets.get(impl_stem, []):
        st = d.split(":")[-1]
        if st.endswith("_ext"):
            continue
        if st in reachable_map and reachable_map[st] not in direct_deps_list:
            direct_deps_list.append(reachable_map[st])

    target_deps = (
        parse_spec_build_dependencies(pyi_path)
        if pyi_path and os.path.isfile(pyi_path)
        else []
    )

    imported_stems: list[str] = []
    if mod_path and os.path.exists(mod_path):
        if rewrite_imports:
            strip_dependency_header(mod_path)
        import_map, _, _ = build_module_resolution_map(
            build_file, lib_pkg, list(reachable_map.values())
        )
        _, raw_imported = rewrite_test_imports(
            mod_path, import_map, dry_run=not rewrite_imports
        )
        imported_stems.extend(raw_imported)
        for _, s in extract_imported_stems(mod_path):
            if s not in imported_stems:
                imported_stems.append(s)

    test_lib_deps = list(direct_deps_list)
    for s in imported_stems:
        if s in reachable_map and reachable_map[s] not in test_lib_deps:
            test_lib_deps.append(reachable_map[s])

    framework_label = "//autofab_py/support/lib:framework"
    if framework_label not in test_lib_deps:
        test_lib_deps.append(framework_label)

    lifecycle_label = "//autofab_py/support/lib:lifecycle"
    if lifecycle_label not in test_lib_deps:
        test_lib_deps.append(lifecycle_label)

    # Canonicalize per ensure_target
    want_list = []
    for d in test_lib_deps:
        if d.startswith("//"):
            want_list.append(d)
        elif d.startswith(":"):
            want_list.append("//" + lib_pkg + ":" + d.lstrip(":"))
        else:
            want_list.append("//" + lib_pkg + ":" + d)
    expected_deps = sorted(set(want_list), key=_dep_sort_key)

    return DerivedTestInfo(
        expected_deps=expected_deps,
        allowed_deps=allowed_deps,
        target_deps=target_deps,
        uses_lifecycle=uses_lifecycle,
    )


def compute_expected_test_deps(
    parent_build_file: str,
    test_name: str,
    build_file: str,
    workspace_root: Optional[str] = None,
    rewrite_imports: bool = False,
) -> Optional[list[str]]:
    """Computes expected pyright_deps for a test target derived from parent BUILD.bazel."""
    info = compute_test_derived_info(
        parent_build_file=parent_build_file,
        test_name=test_name,
        build_file=build_file,
        workspace_root=workspace_root,
        rewrite_imports=rewrite_imports,
    )
    return info.expected_deps if info else None


def check_lib_targets(
    build_file: str,
    parent_build_file: str,
    workspace_root: Optional[str] = None,
) -> list[str]:
    """Verify lib/BUILD.bazel targets and dependencies against part/*/BUILD.bazel."""
    errors: list[str] = []

    if not os.path.isfile(parent_build_file):
        return [f"Parent part BUILD file not found: {parent_build_file}"]
    if not os.path.isfile(build_file):
        return [f"Library BUILD file not found: {build_file}"]

    units = parse_part_units(parent_build_file)
    actual_targets = parse_targets_by_rule(build_file, "pyright_library")
    package = package_of(build_file)

    # 1. Existence checks (exclude _ext units which do not produce lib implementations)
    missing_units = {u for u in units.keys() if not u.endswith("_ext")} - set(
        actual_targets.keys()
    )
    if missing_units:
        errors.append(
            f"Missing pyright_library target(s) in {build_file} for unit(s) declared in {parent_build_file}: "
            f"{sorted(missing_units)}"
        )

    extra_targets = set(actual_targets.keys()) - set(units.keys())
    if extra_targets:
        errors.append(
            f"Target(s) in {build_file} do not correspond to any unit declared in {parent_build_file}: "
            f"{sorted(extra_targets)}"
        )

    # 2. Dependency derivation checks
    for stem, actual_deps in actual_targets.items():
        if stem not in units:
            continue

        info = compute_lib_derived_info(
            parent_build_file,
            stem,
            package=package,
            workspace_root=workspace_root,
        )
        if info is None:
            errors.append(
                f"Target '{stem}' could not resolve package dependencies from {parent_build_file}"
            )
            continue

        if actual_deps != info.expected_deps:
            missing = [d for d in info.expected_deps if d not in actual_deps]
            unexpected = [d for d in actual_deps if d not in info.expected_deps]
            errors.append(
                f"Target '{stem}' in {build_file} has pyright_deps not derived from {parent_build_file}:\n"
                f"  Missing derived deps:   {missing}\n"
                f"  Unexpected / extra deps: {unexpected}\n"
                f"  Actual:   {actual_deps}\n"
                f"  Expected: {info.expected_deps}"
            )

    # 3. Source import boundary checks
    lib_dir = os.path.dirname(os.path.abspath(build_file))
    if os.path.isdir(lib_dir):
        for py_name in sorted(os.listdir(lib_dir)):
            if py_name.endswith(".py"):
                py_path = os.path.join(lib_dir, py_name)
                errors.extend(check_impl_imports(py_path))
                errors.extend(check_singleton_registration(py_path))

    return errors


def generate_lib_build_content(
    build_file: str,
    parent_build_file: str,
    workspace_root: Optional[str] = None,
) -> str:
    """Generates complete lib/BUILD.bazel file content derived from parent BUILD.bazel."""
    root = workspace_root or find_workspace_root(build_file)
    units = parse_part_units(parent_build_file)
    lib_pkg = package_of(build_file)

    targets: list[str] = []
    has_pip = False

    existing_content = read_text(build_file) if os.path.isfile(build_file) else ""

    for stem in units:
        if stem.endswith("_ext"):
            continue

        info = compute_lib_derived_info(
            parent_build_file,
            stem,
            package=lib_pkg,
            workspace_root=root,
        )
        if info is None:
            continue

        target_deps: list[str] = []
        if existing_content:
            span = _find_block(existing_content, "pyright_library", stem)
            if span:
                target_deps.extend(
                    _attr_expr_list(existing_content[span[0] : span[1]], "deps")
                )

        for dep_expr in info.target_deps:
            if dep_expr not in target_deps:
                target_deps.append(dep_expr)

        if any("requirement(" in td for td in target_deps):
            has_pip = True

        rendered_deps = _render_expr_list(target_deps)
        block = (
            "pyright_library(\n"
            f'    name = "{stem}",\n'
            f'    srcs = ["{stem}.py"],\n'
            f"    deps = {rendered_deps},\n"
            f"    pyright_deps = {_render_list(info.expected_deps)},\n"
            '    visibility = ["//visibility:public"],\n'
            ")\n"
        )
        targets.append(block)

    header = (
        f"# {lib_pkg}/BUILD.bazel\n\n"
        'load("//bin:pyright_library.bzl", "pyright_library")\n'
        'load("//autofab_py/support/lib:build_derived_test.bzl", "build_derived_test")\n'
    )
    if has_pip:
        header += 'load("@pip//:requirements.bzl", "requirement")\n'
    header += '\npackage(default_visibility = ["//visibility:public"])\n\n'
    footer = 'build_derived_test(\n    name = "targets_derived_test",\n)\n'

    return header + "\n".join(targets) + "\n" + footer


def ensure_or_update_lib_build(
    build_file: str,
    parent_build_file: Optional[str] = None,
    workspace_root: Optional[str] = None,
) -> bool:
    """Verifies and updates lib/BUILD.bazel directly from parent BUILD.bazel if out of date.

    Returns True if the file was created or updated, False if already up to date.
    """
    if not parent_build_file:
        parent_build_file = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(build_file))), "BUILD.bazel"
        )
    if not os.path.isfile(parent_build_file):
        return False

    errors = check_lib_targets(
        build_file, parent_build_file, workspace_root=workspace_root
    )
    if not errors and os.path.isfile(build_file):
        return False

    new_content = generate_lib_build_content(
        build_file, parent_build_file, workspace_root=workspace_root
    )
    os.makedirs(os.path.dirname(os.path.abspath(build_file)), exist_ok=True)
    if os.path.exists(build_file):
        try:
            os.chmod(build_file, 0o644)
        except OSError:
            pass
    write_text(build_file, new_content)
    try:
        os.chmod(build_file, 0o644)
    except OSError:
        pass
    return True


def check_test_targets(
    build_file: str,
    parent_build_file: str,
    workspace_root: Optional[str] = None,
) -> list[str]:
    """Verify tests/BUILD.bazel targets and dependencies against part/*/BUILD.bazel."""
    errors: list[str] = []

    if not os.path.isfile(parent_build_file):
        return [f"Parent part BUILD file not found: {parent_build_file}"]
    if not os.path.isfile(build_file):
        return [f"Tests BUILD file not found: {build_file}"]

    units = parse_part_units(parent_build_file)
    actual_targets = parse_targets_by_rule(build_file, "pyright_test")
    test_dir = os.path.dirname(os.path.abspath(build_file))

    # 1. Existence checks: only _impl units require tests; _asm units may optionally have tests.
    expected_test_stems = {u for u in units.keys() if u.endswith("_impl")}
    expected_test_names = {f"{stem}_test" for stem in expected_test_stems}
    allowed_test_stems = {
        u for u in units.keys() if u.endswith("_impl") or u.endswith("_asm")
    }
    allowed_test_names = {f"{stem}_test" for stem in allowed_test_stems}

    missing_tests = expected_test_names - set(actual_targets.keys())
    if missing_tests:
        errors.append(
            f"Missing pyright_test target(s) in {build_file} for unit(s) declared in {parent_build_file}: "
            f"{sorted(missing_tests)}"
        )

    extra_tests = set(actual_targets.keys()) - allowed_test_names
    if extra_tests:
        errors.append(
            f"Target(s) in {build_file} do not correspond to any unit declared in {parent_build_file}: "
            f"{sorted(extra_tests)}"
        )

    content = read_text(build_file)
    if "targets_derived_test" in content or "build_derived_test" in content:
        errors.append(
            f"Observed obsolete 'targets_derived_test' / 'build_derived_test' in {build_file}; tests/BUILD.bazel must not declare targets_derived_test."
        )

    # 2. Dependency derivation checks
    parent_pkg = package_of(parent_build_file)
    lib_pkg = f"{parent_pkg}/lib" if parent_pkg else "lib"

    for test_name, actual_deps in actual_targets.items():
        impl_stem = test_name[:-5] if test_name.endswith("_test") else test_name
        if impl_stem not in units:
            continue

        info = compute_test_derived_info(
            parent_build_file=parent_build_file,
            test_name=test_name,
            build_file=build_file,
            lib_pkg=lib_pkg,
            workspace_root=workspace_root,
            rewrite_imports=False,
        )
        if info is None:
            errors.append(
                f"Target '{test_name}' could not resolve package dependencies from {parent_build_file}"
            )
            continue

        if actual_deps != info.expected_deps:
            missing = [d for d in info.expected_deps if d not in actual_deps]
            unexpected = [d for d in actual_deps if d not in info.expected_deps]
            errors.append(
                f"Target '{test_name}' in {build_file} has pyright_deps not derived from {parent_build_file}:\n"
                f"  Missing derived deps:   {missing}\n"
                f"  Unexpected / extra deps: {unexpected}\n"
                f"  Actual:   {actual_deps}\n"
                f"  Expected: {info.expected_deps}"
            )

    # 3. Test import boundary checks
    if os.path.isdir(test_dir):
        for py_name in sorted(os.listdir(test_dir)):
            if py_name.endswith("_test.py"):
                py_path = os.path.join(test_dir, py_name)
                errors.extend(check_test_impl_imports(lib_pkg, py_path))

    return errors


def generate_test_build_content(
    build_file: str,
    parent_build_file: str,
    workspace_root: Optional[str] = None,
) -> str:
    """Generates complete tests/BUILD.bazel file content derived from parent BUILD.bazel."""
    root = workspace_root or find_workspace_root(build_file)
    units = parse_part_units(parent_build_file)
    parent_pkg = package_of(parent_build_file)
    test_pkg = package_of(build_file)
    lib_pkg = f"{parent_pkg}/lib" if parent_pkg else "lib"
    test_dir = os.path.dirname(os.path.abspath(build_file))

    expected_test_stems = sorted([u for u in units.keys() if u.endswith("_impl")])

    targets: list[str] = []
    has_pip = False

    existing_content = read_text(build_file) if os.path.isfile(build_file) else ""

    for stem in expected_test_stems:
        test_name = f"{stem}_test"
        mod_path = os.path.join(test_dir, f"{test_name}.py")

        info = compute_test_derived_info(
            parent_build_file=parent_build_file,
            test_name=test_name,
            build_file=build_file,
            lib_pkg=lib_pkg,
            mod_path=mod_path,
            workspace_root=root,
            rewrite_imports=False,
        )
        if info is None:
            continue

        target_deps: list[str] = []
        if existing_content:
            span = _find_block(existing_content, "pyright_test", test_name)
            if span:
                target_deps.extend(
                    _attr_expr_list(existing_content[span[0] : span[1]], "deps")
                )

        for dep_expr in info.target_deps:
            if dep_expr not in target_deps:
                target_deps.append(dep_expr)

        if any("requirement(" in td for td in target_deps):
            has_pip = True

        rendered_deps = _render_expr_list(target_deps)
        block = (
            "pyright_test(\n"
            f'    name = "{test_name}",\n'
            f'    srcs = ["{test_name}.py"],\n'
            f"    deps = {rendered_deps},\n"
            f"    pyright_deps = {_render_list(info.expected_deps)},\n"
            ")\n"
        )
        targets.append(block)

    header = (
        f"# {test_pkg}/BUILD.bazel\n\n"
        'load("//bin:pyright_library.bzl", "pyright_test")\n'
    )
    if has_pip:
        header += 'load("@pip//:requirements.bzl", "requirement")\n'
    header += '\npackage(default_visibility = ["//visibility:public"])\n\n'

    body = "\n".join(targets)
    return header + (body + "\n" if body else "")


def ensure_or_update_test_build(
    build_file: str,
    parent_build_file: Optional[str] = None,
    workspace_root: Optional[str] = None,
) -> bool:
    """Verifies and updates tests/BUILD.bazel directly from parent BUILD.bazel if out of date.

    Returns True if the file was created or updated, False if already up to date.
    """
    if not parent_build_file:
        parent_build_file = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(build_file))), "BUILD.bazel"
        )
    if not os.path.isfile(parent_build_file):
        return False

    errors = check_test_targets(
        build_file, parent_build_file, workspace_root=workspace_root
    )
    if not errors and os.path.isfile(build_file):
        return False

    new_content = generate_test_build_content(
        build_file, parent_build_file, workspace_root=workspace_root
    )
    os.makedirs(os.path.dirname(os.path.abspath(build_file)), exist_ok=True)
    if os.path.exists(build_file):
        try:
            os.chmod(build_file, 0o644)
        except OSError:
            pass
    write_text(build_file, new_content)
    try:
        os.chmod(build_file, 0o644)
    except OSError:
        pass
    return True
