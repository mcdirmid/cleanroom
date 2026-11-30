"""cross_qa_verify.py - Generic cross-testing verifier for dual_baseline cross_qa role."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def _rewrite_lib_imports(
    content: str,
    from_lib_dir: str,
    to_lib_dir: str,
    scope_prefix: str = "",
) -> str:
    """Rewrite package-relative or dotted lib directory imports using regex."""
    pattern = re.compile(rf"(\b){re.escape(from_lib_dir)}(\b)")
    out = pattern.sub(rf"\1{to_lib_dir}\2", content)
    if scope_prefix:
        out = re.sub(rf"\b{re.escape(scope_prefix)}\.", "", out)
    return out


def _run_cross_pair(
    repo_root: Path,
    unit_dir: Path,
    lib_dir_name: str,
    test_dir_name: str,
    foreign_lib_dir_name: str,
) -> tuple[int, str]:
    """Run tests from test_dir_name against lib_dir_name in an isolated temp sandbox."""
    abs_unit_dir = unit_dir if unit_dir.is_absolute() else (repo_root / unit_dir)
    if abs_unit_dir.is_relative_to(repo_root):
        rel_unit_dir = abs_unit_dir.relative_to(repo_root)
    elif unit_dir.is_absolute():
        rel_unit_dir = Path(*abs_unit_dir.parts[-3:]) if len(abs_unit_dir.parts) >= 3 else Path(abs_unit_dir.name)
    else:
        rel_unit_dir = unit_dir

    lib_src = abs_unit_dir / lib_dir_name
    test_src = abs_unit_dir / test_dir_name
    if not lib_src.is_dir() or not test_src.is_dir():
        return 1, f"[ERROR] Missing directory: {lib_src} or {test_src}"

    with tempfile.TemporaryDirectory(prefix="cross_qa_") as tmp:
        tmp_root = Path(tmp)
        sandbox_unit = tmp_root / rel_unit_dir
        sandbox_lib = sandbox_unit / lib_dir_name
        sandbox_test = sandbox_unit / test_dir_name
        sandbox_lib.mkdir(parents=True, exist_ok=True)
        sandbox_test.mkdir(parents=True, exist_ok=True)

        # Preserve __init__.py chain so package imports resolve cleanly
        curr = repo_root if abs_unit_dir.is_relative_to(repo_root) else abs_unit_dir.parents[len(rel_unit_dir.parts) - 1]
        sandbox_curr = tmp_root
        for part in rel_unit_dir.parts:
            curr = curr / part
            sandbox_curr = sandbox_curr / part
            sandbox_curr.mkdir(parents=True, exist_ok=True)
            init_file = curr / "__init__.py"
            if init_file.is_file():
                shutil.copyfile(init_file, sandbox_curr / "__init__.py")
            elif not (sandbox_curr / "__init__.py").exists():
                (sandbox_curr / "__init__.py").write_text("", encoding="utf-8")

        ws_scope = rel_unit_dir.parts[-3] if len(rel_unit_dir.parts) >= 3 else ""
        scope_prefix = f"{ws_scope}.parts" if ws_scope else ""

        for py_file in sorted(lib_src.glob("*.py")):
            lib_text = py_file.read_text(encoding="utf-8", errors="replace")
            if scope_prefix:
                lib_text = re.sub(rf"\b{re.escape(scope_prefix)}\.", "", lib_text)
            (sandbox_lib / py_file.name).write_text(lib_text, encoding="utf-8")

        test_files = sorted(test_src.glob("*_test.py"))
        pretense_files = sorted(test_src.glob("*_pretense.py"))
        for tf in test_files + pretense_files:
            rewritten = _rewrite_lib_imports(
                tf.read_text(encoding="utf-8", errors="replace"),
                foreign_lib_dir_name,
                lib_dir_name,
                scope_prefix=scope_prefix,
            )
            (sandbox_test / tf.name).write_text(rewritten, encoding="utf-8")

        env = os.environ.copy()
        extra_paths = [
            str(sandbox_unit.parent),
            str(tmp_root),
            str(repo_root),
        ]
        pkg_root = str(Path(__file__).resolve().parents[2])
        if pkg_root not in extra_paths:
            extra_paths.append(pkg_root)
        autofab_py_cand = repo_root / "autofab_py"
        if autofab_py_cand.is_dir() and str(autofab_py_cand) not in extra_paths:
            extra_paths.append(str(autofab_py_cand))
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            os.pathsep.join(extra_paths) + os.pathsep + existing_pp
            if existing_pp
            else os.pathsep.join(extra_paths)
        )

        if pretense_files and not test_files:
            pretense_bin = shutil.which("pretense")
            cmd = (
                [pretense_bin, str(sandbox_test)]
                if pretense_bin
                else [
                    sys.executable,
                    "-c",
                    "import sys; from pretense.parts.pretense.lib.pretense_impl import main; sys.exit(main())",
                    str(sandbox_test),
                ]
            )
        else:
            cmd = [sys.executable, "-m", "pytest", str(sandbox_test), "--tb=short", "-q"]
        proc = subprocess.run(
            cmd,
            cwd=str(tmp_root),
            env=env,
            capture_output=True,
            text=True,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        out = out.replace(str(tmp_root) + os.sep, "")
        return proc.returncode, out


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    repo_root = Path.cwd()

    if len(args) == 5:
        unit_dir_str, _unit_name, target_lib, foreign_test, foreign_lib = args
        unit_dir = Path(unit_dir_str)
        rc, out = _run_cross_pair(repo_root, unit_dir, target_lib, foreign_test, foreign_lib)
        print(f"=== Cross-Test: {unit_dir_str}/{foreign_test} on {unit_dir_str}/{target_lib} (exit={rc}) ===")
        print(out.strip())
        return 0 if rc == 0 else 1

    if len(args) != 6:
        print(
            "usage: python -m support.lib.cross_qa_verify <unit_dir> <unit_name> (<target_lib> <foreign_test> <foreign_lib> | <lib_a> <tests_a> <lib_b> <tests_b>)",
            file=sys.stderr,
        )
        return 2

    unit_dir_str, _unit_name, lib_a, tests_a, lib_b, tests_b = args
    unit_dir = Path(unit_dir_str)

    rc1, out1 = _run_cross_pair(repo_root, unit_dir, lib_a, tests_b, lib_b)
    rc2, out2 = _run_cross_pair(repo_root, unit_dir, lib_b, tests_a, lib_a)

    print(f"=== Cross-Test Pair 1: {unit_dir_str}/{tests_b} on {unit_dir_str}/{lib_a} (exit={rc1}) ===")
    print(out1.strip())
    print(f"\n=== Cross-Test Pair 2: {unit_dir_str}/{tests_a} on {unit_dir_str}/{lib_b} (exit={rc2}) ===")
    print(out2.strip())

    return 0 if (rc1 == 0 and rc2 == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
