"""Check the Redundant Print export (scripts/export_ground_truth.py --smell redundant_print).

Part 1: the generated CSV reproduces the numbers of the definition (section 4).
Part 2: every catalogue check really reports a problem: each case takes a correct
        row, breaks one value and expects exactly one problem.

Usage: python tests/check_print_export.py      (after running the exporter)
"""

import csv
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from export_ground_truth import read_print_rows

TRUTH = ROOT / "ground_truth" / "groundTruthRedundantPrint.csv"

GOOD = {"file": "a.spec.js", "line": 42, "method": "log", "block_line": 30,
        "label": "RP1_TEST_PRINT", "notes": None}
OUTSIDE = {**GOOD, "label": "N4_OUTSIDE", "block_line": None}

# (what is broken, the row)
BROKEN = [
    ("line empty", {**GOOD, "line": None}),
    ("line is not a whole number", {**GOOD, "line": 42.5}),
    ("unknown method", {**GOOD, "method": "print"}),
    ("label empty", {**GOOD, "label": None}),
    ("unknown label", {**GOOD, "label": "RP4"}),
    ("block_line missing", {**GOOD, "block_line": None}),
    ("block_line after line", {**GOOD, "block_line": 43}),
    ("N4_OUTSIDE with a block_line", {**OUTSIDE, "block_line": 30}),
    ("open question left", {**GOOD, "notes": "UNSURE: hook?"}),
]


def expect(label: str, found, expected) -> int:
    """Print one line; return 1 if the value is wrong, else 0."""
    ok = found == expected
    print(f"  {'ok   ' if ok else 'WRONG'} {label}: {found}" + ("" if ok else f", expected {expected}"))
    return 0 if ok else 1


def problems_of(rows: list) -> int:
    problems = []
    read_print_rows(rows, problems)
    return len(problems)


def main() -> None:
    print("1. Numbers of the definition")
    with TRUTH.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    errors = expect("redundant prints", len(rows), 48)
    errors += expect("files", len({r["file"] for r in rows}), 7)
    errors += expect("categories", dict(Counter(r["category"] for r in rows)),
                     {"RP1_TEST_PRINT": 46, "RP3_CATCH_PRINT": 2})

    print("\n2. Broken rows (each must give exactly 1 problem)")
    errors += expect("two correct rows, problems", problems_of([GOOD, {**OUTSIDE, "line": 50}]), 0)
    for label, row in BROKEN:
        errors += expect(label, problems_of([row]), 1)
    errors += expect("same call twice", problems_of([GOOD, GOOD]), 1)

    print("\nRedundant Print export: " + ("OK" if errors == 0 else f"{errors} problem(s)"))
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
