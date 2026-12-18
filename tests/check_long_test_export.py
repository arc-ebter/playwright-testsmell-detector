"""Check the Long Test export (scripts/export_ground_truth.py --smell long_test).

Part 1: the generated CSVs reproduce the numbers published in the definition
        (long-test-definition-v1.md, sections 4 and 5).
Part 2: every catalogue check really reports a problem: each case below takes a
        correct row, breaks one value and expects exactly one problem.

Usage: python tests/check_long_test_export.py      (after running the exporter)
"""

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from export_ground_truth import read_hook_rows, read_long_test_rows

TRUTH = ROOT / "ground_truth"

# Definition section 4: code lines > N -> (all lines, browser excluded, steps excluded)
SENSITIVITY = {20: (39, 34, 38), 30: (22, 16, 21), 41: (13, 9, 12), 50: (11, 8, 10)}

GOOD_TEST = {"file": "a.spec.js", "line": 10, "title": "t", "kind": "test", "skipped": "No",
             "body_open_line": 10, "end_line": 40, "code_lines": 25, "browser_lines": 3,
             "steps": 0, "notes": None}
GOOD_HOOK = {"file": "a.spec.js", "line": 2, "name": "beforeEach", "body_open_line": 2,
             "end_line": 5, "notes": None}

# (what is broken, changed values)
BROKEN_TESTS = [
    ("line is not a whole number", {"line": 10.5}),
    ("line is 0", {"line": 0}),
    ("end_line empty", {"end_line": None}),
    ("body opens before the test", {"body_open_line": 9}),
    ("body ends before it opens", {"body_open_line": 41}),
    ("long test without code_lines", {"code_lines": None}),
    ("long test without steps", {"steps": None}),
    ("short test with code_lines", {"end_line": 23, "browser_lines": None, "steps": None}),
    ("more browser than code lines", {"browser_lines": 26}),
    ("negative steps", {"steps": -1}),
    ("unknown kind", {"kind": "test.slow"}),
    ("skipped is not Yes / No", {"skipped": "maybe"}),
    ("empty title", {"title": " "}),
    ("open question left", {"notes": "unsure R4: ..."}),
]
BROKEN_HOOKS = [
    ("unknown hook name", {"name": "before"}),
    ("hook ends before it opens", {"end_line": 1}),
    ("hook note unsure", {"notes": "UNSURE"}),
]


def read_csv(name: str) -> list:
    with (TRUTH / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def expect(label: str, found, expected) -> int:
    """Print one line; return 1 if the value is wrong, else 0."""
    ok = found == expected
    print(f"  {'ok   ' if ok else 'WRONG'} {label}: {found}" + ("" if ok else f", expected {expected}"))
    return 0 if ok else 1


def check_numbers() -> int:
    blocks, hooks = read_csv("groundTruthTestBlocks.csv"), read_csv("groundTruthHookBlocks.csv")
    tests = read_csv("groundTruthLongTest.csv")
    counted = [(int(r["code_lines"]), int(r["browser_lines"]), int(r["steps"]))
               for r in tests if r["code_lines"]]
    errors = expect("tests", len(tests), 207)
    errors += expect("files", len({r["file"] for r in tests}), 25)
    errors += expect("counted tests", len(counted), 121)
    errors += expect("tests with browser lines", sum(1 for c in counted if c[1]), 35)
    errors += expect("browser lines in total", sum(c[1] for c in counted), 277)
    errors += expect("hooks", len(hooks), 24)
    errors += expect("test blocks with end_line", sum(1 for r in blocks if r["end_line"]), 207)
    for n, expected in SENSITIVITY.items():
        found = (sum(1 for code, _, _ in counted if code > n),
                 sum(1 for code, browser, _ in counted if code - browser > n),
                 sum(1 for code, _, steps in counted if code > n and steps == 0))
        errors += expect(f"code lines > {n} (all, no browser, no steps)", found, expected)
    return errors


def problems_of(reader, rows: list) -> list:
    problems = []
    reader(rows, problems)
    return problems


def check_broken_rows() -> int:
    errors = expect("correct test row, problems", len(problems_of(read_long_test_rows, [GOOD_TEST])), 0)
    errors += expect("correct hook row, problems", len(problems_of(read_hook_rows, [GOOD_HOOK])), 0)
    for label, change in BROKEN_TESTS:
        errors += expect(label, len(problems_of(read_long_test_rows, [{**GOOD_TEST, **change}])), 1)
    for label, change in BROKEN_HOOKS:
        errors += expect(label, len(problems_of(read_hook_rows, [{**GOOD_HOOK, **change}])), 1)
    errors += expect("same test twice", len(problems_of(read_long_test_rows, [GOOD_TEST, GOOD_TEST])), 1)
    errors += expect("same hook twice", len(problems_of(read_hook_rows, [GOOD_HOOK, GOOD_HOOK])), 1)
    return errors


def main() -> None:
    print("1. Numbers of the definition")
    errors = check_numbers()
    print("\n2. Broken rows (each must give exactly 1 problem)")
    errors += check_broken_rows()
    print("\nLong Test export: " + ("OK" if errors == 0 else f"{errors} problem(s)"))
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
