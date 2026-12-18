"""Check print_rules.py: the label of every console call.

Part 1: the hand-written fixture tests/fixtures/redundant_print_synthetic.spec.js.
        The expected label is written next to each call ('// expect: RP1_TEST_PRINT').
Part 2: the Redundant Print corpus against the frozen catalogue, all calls,
        also those that are not smells.
Part 3: the detector: it reports exactly the calls with an RP label, severity low.

Usage: python tests/check_print_rules.py
"""

import re
import sys
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from block_extractor import extract_file
from detectors.redundant_print import RedundantPrintDetector
from print_rules import label_prints

FIXTURE = ROOT / "tests" / "fixtures" / "redundant_print_synthetic.spec.js"
CORPUS = ROOT / "tests" / "fixtures" / "redundant_print"
CATALOGUE = ROOT / "ground_truth" / "redundant_print_catalogue_v1_frozen.xlsx"


def detected_labels(path: Path) -> dict:
    """{(file, line): (method, label)} for every console call of one file."""
    return {(path.name, call.line): (call.method, call.label)
            for call in label_prints(*extract_file(str(path)))}


def fixture_labels() -> dict:
    """{(file, line): (method, label)} read from the '// expect:' comments."""
    expected = {}
    for number, line in enumerate(FIXTURE.read_text(encoding="utf-8").splitlines(), start=1):
        comment = re.search(r"// expect: (\w+)", line)
        if comment:
            method = re.search(r"console\.(\w+)\(", line).group(1)
            expected[(FIXTURE.name, number)] = (method, comment.group(1))
    return expected


def catalogue_labels() -> dict:
    """{(file, line): (method, label)} read from the sheet 'prints'."""
    sheet = load_workbook(CATALOGUE, read_only=True, data_only=True)["prints"]
    return {(file, line): (method, label)
            for file, line, method, _, label, *_ in sheet.iter_rows(min_row=2, values_only=True) if file}


def compare(found: dict, expected: dict) -> int:
    """Print every difference; return how many there are."""
    wrong = 0
    for key in sorted(set(found) | set(expected)):
        if found.get(key) != expected.get(key):
            print(f"  WRONG {key[0]}:{key[1]}: {found.get(key)}, expected {expected.get(key)}")
            wrong += 1
    print(f"  {len(expected)} calls expected, {len(found)} found, {wrong} wrong")
    return wrong


def check_detector(files: list, expected: dict) -> int:
    """The findings must be the RP rows of the expected labels, and nothing else."""
    detector = RedundantPrintDetector()
    results = [result for path in files for result in detector.scan(str(path))]
    found = {(Path(r.file).name, r.line, r.pattern_type, r.severity) for r in results}
    smells = {key + (label, "low") for key, (_, label) in expected.items() if label.startswith("RP")}
    for row in sorted(found ^ smells):
        print(f"  WRONG {row[0]}:{row[1]}: {row[2]} {'not expected' if row in found else 'not reported'}")
    print(f"  {len(smells)} findings expected, {len(results)} reported, {len(found ^ smells)} wrong")
    return len(found ^ smells)


def main() -> None:
    print("1. Synthetic fixture")
    wrong = compare(detected_labels(FIXTURE), fixture_labels())

    print("\n2. Redundant Print corpus against the catalogue")
    files = sorted(CORPUS.glob("*.js"))
    print(f"  {len(files)} files")
    found = {}
    for path in files:
        found.update(detected_labels(path))
    wrong += compare(found, catalogue_labels())

    print("\n3. Detector: fixture and corpus")
    wrong += check_detector([FIXTURE], fixture_labels())
    wrong += check_detector(files, catalogue_labels())

    print("\nRedundant Print: " + ("OK" if wrong == 0 else f"{wrong} problem(s)"))
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    main()
