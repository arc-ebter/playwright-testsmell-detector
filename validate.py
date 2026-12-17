"""Validate detector output against a ground truth CSV.

Computes Precision, Recall and F1 by comparing detections against
manually labelled ground truth.

  python validate.py <corpus> <csv>                           Sleepy Test (default)
  python validate.py <corpus> <csv> --smell fragile_locator   Fragile Locator, stage (b)
  python validate.py <corpus> <csv> --smell missing_assertion Missing Assertion, stage (b)
  python validate.py <corpus> <csv> --extraction              Fragile Locator, stage (a)
  python validate.py <corpus> <csv> --blocks                  Test blocks, stage (a)

Detections are matched on the composite key (normalized_path, line, smell_type).
Stage (a) checks that every locator or test is found, so it matches on
(normalized_path, line); --blocks also compares title, kind and skipped.

Known limitation: two detections on the same line (e.g. two test declarations
or two locators written on one line) share one key, so only one of them is
compared. The script warns when this happens; adding the column to the key
is the planned fix.
"""

import sys
import csv
import argparse
from pathlib import Path
from typing import Dict, Iterable, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from scanner import TestSmellScanner
from detectors.sleepy_test import SleepyTestDetector

SMELLS = ["sleepy_test", "fragile_locator", "missing_assertion"]

# A finding is identified by (path, line, smell_type); in stage (a) by (path, line).
Key = Tuple

# Columns the ground truth CSV must have in each mode.
REQUIRED_COLUMNS = {
    "smell": {"file", "line", "smell_type"},
    "extraction": {"file", "line"},
    "blocks": {"file", "line", "title", "kind", "skipped"},
}


def normalize_key_path(file_path: str) -> str:
    """Reduce any path to its bare filename, lowercased.

    Corpus files are flat, so the filename alone identifies the file,
    independent of absolute vs. relative form or the working directory.
    This avoids filesystem resolution entirely. Path.name splits on the
    separators of the running system: '/' everywhere, '\\' only on Windows.
    Paths in the CSVs and the scanner's own paths therefore match on each
    system, but a Windows path read on Linux would not be split.
    """
    return Path(file_path).name.lower()


def load_ground_truth(csv_path: Path, mode: str) -> Dict[Key, dict]:
    """Read the labelled ground truth into {composite key: row}.

    mode is 'smell' (stage b), 'extraction' or 'blocks' (stage a).
    """
    expected: Dict[Key, dict] = {}

    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)

        missing = REQUIRED_COLUMNS[mode] - set(reader.fieldnames or [])
        if missing:
            sys.exit(f"Ground truth is missing column(s): {', '.join(sorted(missing))}")

        for row_number, row in enumerate(reader, start=2):
            if not row.get("file", "").strip():
                continue  # tolerate trailing blank rows from Excel

            try:
                line = int(row["line"])
            except (TypeError, ValueError):
                sys.exit(f"Row {row_number}: line '{row.get('line')}' is not an integer.")

            key = (normalize_key_path(row["file"].strip()), line)
            if mode == "smell":
                key += (row["smell_type"].strip(),)
            if key in expected:
                print(f"Warning: duplicate ground truth row {row_number}: {key}")
            expected[key] = row

    return expected


def keyed(pairs: Iterable[Tuple[Key, object]]) -> Dict[Key, object]:
    """Build {key: value} from detections, warning when two share a key.

    A shared key means two detections on the same line; only the last one
    is kept, so the other is not compared (see the module docstring).
    """
    result: Dict[Key, object] = {}
    shared = set()
    for key, value in pairs:
        if key in result:
            shared.add(key)
        result[key] = value
    if shared:
        print(f"Warning: {len(shared)} key(s) hold more than one detection on the same line; "
              "only one per key is compared:")
        for key in sorted(shared):
            print(f"  {key[0]}:{key[1]}")
    return result


def make_detector(smell: str):
    """Create the detector to validate.

    Fragile Locator and Missing Assertion are imported only when asked for, so validating Sleepy Test
    still works on a machine without esprima installed.
    """
    if smell == "fragile_locator":
        from detectors.fragile_locator import FragileLocatorDetector
        return FragileLocatorDetector()
    if smell == "missing_assertion":
        from detectors.missing_assertion import MissingAssertionDetector
        return MissingAssertionDetector()
    return SleepyTestDetector()


def collect_detections(root: Path, smell: str) -> Dict[Key, str]:
    """Run one detector over the corpus: {key: pattern_type}."""
    detector = make_detector(smell)
    report = TestSmellScanner([detector]).scan_path(str(root))

    skipped = getattr(detector, "skipped_files", [])
    if skipped:
        print(f"Warning: {len(skipped)} file(s) could not be read and were skipped.")

    return keyed(
        ((normalize_key_path(result.file), result.line, result.smell_type), result.pattern_type)
        for result in report.results
    )


def collect_locators(root: Path) -> Dict[Key, str]:
    """Stage (a): every locator the extractor finds, robust ones included."""
    from locator_extractor import extract_path
    occurrences, _ = extract_path(str(root))
    return keyed(
        ((normalize_key_path(o.file), o.line), " ".join(o.expression.split()))
        for o in occurrences
    )


def collect_test_blocks(root: Path) -> Dict[Key, Tuple[str, str, str]]:
    """Stage (a) for test blocks: {key: (title, kind, skipped)}, skipped as Yes/No."""
    from block_extractor import extract_path
    tests, _ = extract_path(str(root))
    return keyed(
        ((normalize_key_path(t.file), t.line), (t.title, t.kind, "Yes" if t.skipped else "No"))
        for t in tests
    )


def print_field_mismatches(matched: set, expected: Dict[Key, dict], detected: Dict[Key, tuple]) -> None:
    """For matched tests, do title, kind and skipped agree with the ground truth?"""
    if not matched:
        return
    wrong = []
    for key in sorted(matched):
        row = expected[key]
        truth = (row["title"].strip(), row["kind"].strip(), row["skipped"].strip())
        found = tuple(value.strip() for value in detected[key])
        if truth != found:
            wrong.append((key, truth, found))
    correct = len(matched) - len(wrong)
    print(f"\n  Fields correct (title, kind, skipped): {correct} of {len(matched)}")
    for key, truth, found in wrong:
        print(f"    {key[0]}:{key[1]}  detected {found}, ground truth {truth}")


def compute_metrics(tp: int, fp: int, fn: int) -> dict:
    """Precision, recall and F1, defined as 0.0 where the denominator is 0."""
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall)
        else 0.0
    )
    return {"precision": precision, "recall": recall, "f1": f1}


def print_keys(title: str, keys: set) -> None:
    if not keys:
        return
    print(f"\n{title} ({len(keys)}):")
    for key in sorted(keys):
        smell = f"  [{key[2]}]" if len(key) > 2 else ""
        print(f"  {key[0]}:{key[1]}{smell}")


def print_category_accuracy(matched: set, expected: Dict[Key, dict], detected: Dict[Key, str]) -> None:
    """For matched findings, does the detector name the same category as the ground truth?"""
    if not matched or "category" not in next(iter(expected.values())):
        return
    wrong = sorted(k for k in matched if expected[k]["category"].strip() != detected[k])
    correct = len(matched) - len(wrong)
    print(f"\n  Category correct: {correct} of {len(matched)} ({correct / len(matched):.3f})")
    for key in wrong:
        print(f"    {key[0]}:{key[1]}  detected {detected[key]}, ground truth {expected[key]['category'].strip()}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate detector output against a ground truth CSV."
    )
    parser.add_argument("root", help="Directory of labelled test files to scan.")
    parser.add_argument("ground_truth", help="Path to the ground truth CSV.")
    parser.add_argument("--smell", choices=SMELLS, default="sleepy_test",
                        help="Detector to validate (default: sleepy_test).")
    stage_a = parser.add_mutually_exclusive_group()
    stage_a.add_argument("--extraction", action="store_true",
                         help="Stage (a): check that every catalogued locator is found.")
    stage_a.add_argument("--blocks", action="store_true",
                         help="Stage (a): check that every catalogued test is found.")
    args = parser.parse_args()
    mode = "blocks" if args.blocks else "extraction" if args.extraction else "smell"

    root = Path(args.root)
    csv_path = Path(args.ground_truth)

    if not root.is_dir():
        sys.exit(f"Corpus directory not found: {root}")
    if not csv_path.is_file():
        sys.exit(f"Ground truth file not found: {csv_path}")

    expected = load_ground_truth(csv_path, mode)
    if args.blocks:
        detected = collect_test_blocks(root)
    elif args.extraction:
        detected = collect_locators(root)
    else:
        detected = collect_detections(root, args.smell)

    true_positives = set(detected) & set(expected)
    false_positives = set(detected) - set(expected)
    false_negatives = set(expected) - set(detected)

    metrics = compute_metrics(
        len(true_positives), len(false_positives), len(false_negatives)
    )

    if args.blocks:
        print("Validation Report: test block extraction, stage (a)")
    elif args.extraction:
        print("Validation Report: locator extraction, stage (a)")
    elif args.smell in ("fragile_locator", "missing_assertion"):
        print(f"Validation Report: {args.smell}, stage (b)")
    else:
        print("Validation Report")
    print(f"  Ground truth entries: {len(expected)}")
    print(f"  Detections:           {len(detected)}")
    print(f"  True positives  (TP): {len(true_positives)}")
    print(f"  False positives (FP): {len(false_positives)}")
    print(f"  False negatives (FN): {len(false_negatives)}")
    print()
    print(f"  Precision: {metrics['precision']:.3f}")
    print(f"  Recall:    {metrics['recall']:.3f}")
    print(f"  F1:        {metrics['f1']:.3f}")

    if args.blocks:
        print_field_mismatches(true_positives, expected, detected)
    elif not args.extraction:
        print_category_accuracy(true_positives, expected, detected)

    print_keys("False positives (detected, not in ground truth)", false_positives)
    print_keys("False negatives (in ground truth, not detected)", false_negatives)


if __name__ == "__main__":
    main()