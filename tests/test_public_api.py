"""Protect the reviewed public method signatures across supported Python versions."""

import ast
import inspect
from pathlib import Path

from smm_client import __all__ as public_exports
from smm_client import assets, connection, geometry, missions, organizations, search, types


def public_signatures():
    """Read source annotations without evaluating forward references or importing optional types."""
    yield "Exports: " + ", ".join(sorted(public_exports))
    for module in (assets, connection, geometry, missions, organizations, search, types):
        tree = ast.parse(inspect.getsource(module))
        for cls in tree.body:
            if not isinstance(cls, ast.ClassDef) or cls.name.startswith("_"):
                continue
            assert ast.get_docstring(cls), cls.name
            name = f"{module.__name__}.{cls.name}"
            yield name
            for method in cls.body:
                if not isinstance(method, ast.FunctionDef):
                    continue
                if method.name.startswith("_") and method.name not in {"__init__", "__enter__", "__exit__"}:
                    continue
                if not method.name.startswith("_"):
                    assert ast.get_docstring(method), method.name
                assert method.returns is not None, method.name
                modifiers = " ".join(f"@{ast.unparse(d)}" for d in method.decorator_list)
                signature = f"{method.name}({ast.unparse(method.args)}) -> {ast.unparse(method.returns)}"
                yield f"{name}.{signature}" + (f" {modifiers}" if modifiers else "")


def test_public_signatures():
    baseline = Path(__file__).with_name("public_api.txt").read_text(encoding="utf-8")
    assert sorted(public_signatures()) == baseline.splitlines()
