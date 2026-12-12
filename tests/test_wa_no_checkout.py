"""Only ordering.py may touch a checkout, and only bot_confirm._confirmed_order (the confirm handler) may call Ordering.execute."""
import ast
import pathlib
import re

from fridge_to_fork.wa.swiggy_api import SwiggyApi

WA = pathlib.Path(__file__).resolve().parent.parent / "fridge_to_fork" / "wa"
FORBIDDEN = re.compile(r"checkout|place_order|confirm_order|payment|CheckoutRun|order_hook|food", re.I)
ALLOWED_WORDS = ("can_checkout", "CART_NOT_READY", "Open Swiggy to check out", "check out", "checkout yet", "won't let you check out")


def _identifiers(tree):
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            yield (getattr(n, "module", "") or "") + " " + " ".join(a.name for a in n.names)
        elif isinstance(n, ast.Name):
            yield n.id
        elif isinstance(n, ast.Attribute):
            yield n.attr
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield n.name


# ordering.py wraps the guarded checkout; bot_confirm.py is the confirm flow that names it (checked below).
EXEMPT = {"ordering.py", "bot_confirm.py", "copy.py"}  # copy.py is only wording


def test_no_other_wa_module_imports_or_calls_a_checkout_function():
    bad = []
    for f in WA.glob("*.py"):
        if f.name in EXEMPT:
            continue
        for ident in _identifiers(ast.parse(f.read_text(encoding="utf-8"))):
            if FORBIDDEN.search(ident) and ident not in ("can_checkout", "_fetch_payment"):  # _fetch_payment: read-only list of pay options
                bad.append((f.name, ident))
    assert bad == []


def test_only_the_confirm_handler_calls_ordering_execute():
    callers = []
    for f in WA.glob("*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for n in ast.walk(fn):
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "execute" and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "ordering":
                        callers.append((f.name, fn.name))
    assert set(callers) == {("bot_confirm.py", "_confirmed_order")}, callers


def test_wa_modules_import_nothing_from_the_checkout_or_food_modules():
    for f in WA.glob("*.py"):
        if f.name == "ordering.py":
            continue
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            mods = [n.module or ""] if isinstance(n, ast.ImportFrom) else [a.name for a in n.names] if isinstance(n, ast.Import) else []
            for m in mods:
                assert not re.search(r"(^|\.)(food|order_hooks|checkout)(\.|$)", m), (f.name, m)


def test_the_swiggy_facade_has_no_method_that_could_place_an_order():
    methods = [m for m in dir(SwiggyApi) if not m.startswith("_")]
    assert methods and not [m for m in methods if re.search(r"checkout|place|confirm|pay", m, re.I)]
