"""Check long_test_rules.py and the Long Test detector.

Part 1: the hand-written fixture tests/fixtures/long_test_synthetic.spec.js.
        Every expected value was counted by reading the fixture.
Part 2: the Long Test corpus against the hand-labelled counts. Short tests have
        no labels; they cannot have more than 20 code lines (definition section 9).
Part 3: severity at the limits, and the detector's finding on the fixture.

Usage: python tests/check_long_test_rules.py
"""

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from block_extractor import extract_file
from detectors.long_test import LongTestDetector
from long_test_rules import measure_test, severity

FIXTURE = ROOT / "tests" / "fixtures" / "long_test_synthetic.spec.js"
CORPUS = ROOT / "tests" / "fixtures" / "long_test"
TRUTH = ROOT / "ground_truth" / "groundTruthLongTest.csv"

# title -> (code lines, browser lines, steps)
EXPECTED = {
    "block body on one line": (0, 0, 0),
    "expression body on one line": (1, 0, 0),
    "expression body on three lines": (3, 0, 0),
    "multi-line declaration and options": (2, 0, 0),
    "code on the brace lines": (1, 0, 0),
    "skipped test is measured": (1, 0, 0),
    "comments and blank lines": (3, 0, 0),
    "only comments": (0, 0, 0),
    "multi-line statement and closing lines": (5, 0, 0),
    "two statements on one line": (1, 0, 0),
    "multi-line template strings": (6, 0, 0),
    "expression body ending in a template": (3, 0, 0),
    "browser: block callback": (4, 2, 0),
    "browser: callback on the call line": (2, 0, 0),
    "browser: expression on its own line": (3, 1, 0),
    "browser: expression shares first and last line": (4, 2, 0),
    "browser: parameters and arguments are test code": (6, 2, 0),
    "browser: all six methods": (18, 6, 0),
    "browser: nested callbacks count once": (8, 6, 0),
    "browser: not a browser callback": (10, 0, 0),
    "steps, one nested": (6, 0, 2),
    "exactly 30 lines": (30, 0, 0),
    "exactly 31 lines": (31, 0, 0),
}


def measure_file(path: Path) -> dict:
    """{(line, title): (code lines, browser lines, steps)} for every test of a file."""
    tokens, tests, _ = extract_file(str(path))
    result = {}
    for test in tests:
        counts = measure_test(tokens, test)
        result[(test.line, test.title)] = (counts.code_lines, counts.browser_lines, counts.steps)
    return result


def check_fixture() -> int:
    found = {title: counts for (_, title), counts in measure_file(FIXTURE).items()}
    wrong = 0
    for title in sorted(set(found) | set(EXPECTED)):
        if found.get(title) != EXPECTED.get(title):
            print(f"  WRONG {title}: {found.get(title)}, expected {EXPECTED.get(title)}")
            wrong += 1
    print(f"  {len(EXPECTED) - wrong} of {len(EXPECTED)} cases correct")
    return wrong


def check_corpus() -> int:
    with TRUTH.open(encoding="utf-8", newline="") as handle:
        rows = {(row["file"], int(row["line"])): row for row in csv.DictReader(handle)}
    found = {(path.name, line): counts for path in sorted(CORPUS.glob("*.js"))
             for (line, _), counts in measure_file(path).items()}

    wrong = counted = 0
    for key in sorted(set(rows) | set(found)):
        row, counts = rows.get(key), found.get(key)
        if row is None or counts is None:
            print(f"  WRONG {key[0]}:{key[1]}: test only in the {'corpus' if row is None else 'ground truth'}")
            wrong += 1
        elif row["code_lines"]:
            counted += 1
            truth = (int(row["code_lines"]), int(row["browser_lines"]), int(row["steps"]))
            if counts != truth:
                print(f"  WRONG {key[0]}:{key[1]}: {counts}, ground truth {truth}")
                wrong += 1
        elif counts[0] > 20:
            print(f"  WRONG {key[0]}:{key[1]}: short test with {counts[0]} code lines")
            wrong += 1
    print(f"  {len(rows)} tests ({counted} counted, {len(rows) - counted} short), {wrong} wrong")
    return wrong


def check_detector() -> int:
    """Severity at 30/31 and 50/51; only 'exactly 31 lines' of the fixture is a finding."""
    found = [severity(n) for n in (0, 30, 31, 50, 51)]
    findings = [(r.code_snippet, r.severity, r.message)
                for r in LongTestDetector().scan(str(FIXTURE))]
    wrong = 0
    for label, value, expected in (
        ("severity of 0, 30, 31, 50, 51 lines", found, [None, None, "medium", "medium", "high"]),
        ("findings in the fixture", findings,
         [("test('exactly 31 lines')", "medium",
           "Test has 31 code lines (threshold 30), 0 of them browser code, 0 test.step blocks")]),
    ):
        ok = value == expected
        print(f"  {'ok   ' if ok else 'WRONG'} {label}" + ("" if ok else f": {value}"))
        wrong += 0 if ok else 1
    return wrong


def main() -> None:
    print("1. Synthetic fixture")
    wrong = check_fixture()
    print("\n2. Long Test corpus (code lines, browser lines, steps)")
    wrong += check_corpus()
    print("\n3. Severity and detector")
    wrong += check_detector()
    print("\nLong Test counting: " + ("OK" if wrong == 0 else f"{wrong} problem(s)"))
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
