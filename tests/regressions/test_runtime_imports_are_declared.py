"""Every package app/ imports is a declared runtime dependency.

The image installs without the dev group. cryptography came in only through
moto (dev), so app/dm passed every local test and then crashed the container.
"""

import ast
import re
import sys
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Packages of our own that live in packages/*/ count too.
FIRST_PARTY = {"app", "scripts", "packages"} | {
    folder.parent.name for folder in (ROOT / "packages").glob("*/*/__init__.py")
}


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _locked_runtime() -> set[str]:
    """The declared dependencies plus everything they pull in, from uv.lock."""
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    by_name: dict[str, set[str]] = {}
    for package in lock["package"]:
        deps = list(package.get("dependencies", []))
        for extra in package.get("optional-dependencies", {}).values():
            deps += extra
        by_name.setdefault(package["name"], set()).update(d["name"] for d in deps)
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    todo = [_normal(re.split(r"[\[<>=!~; ]", d, maxsplit=1)[0]) for d in project["dependencies"]]
    seen: set[str] = set()
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo += by_name.get(name, set())
    return seen


def _imports(path: Path) -> set[str]:
    """Top-level packages imported when the module loads (not inside functions)."""
    found: set[str] = set()
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return found


def test_app_imports_only_declared_packages():
    runtime, providers = _locked_runtime(), packages_distributions()
    missing = {
        f"{path.relative_to(ROOT)}: {name}"
        for path in (ROOT / "app").rglob("*.py")
        for name in _imports(path) - sys.stdlib_module_names - FIRST_PARTY
        if not any(_normal(dist) in runtime for dist in providers.get(name, [name]))
    }
    assert not missing, f"Add to [project] dependencies: {sorted(missing)}"
