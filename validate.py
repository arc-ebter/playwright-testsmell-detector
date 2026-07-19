"""Validate detector output against a ground truth CSV.

Computes Precision, Recall and F1 by comparing detections against
manually labelled ground truth, matching on the composite key
(normalized_path, line, smell_type).
"""

import sys
import csv
import argparse
from pathlib import Path
from typing import Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from scanner import TestSmellScanner
from detectors.sleepy_test import SleepyTestDetector

# A finding is identified by (path, line, smell_type).
Key = Tuple[str, int, str]


def normalize_path(file_path: str, root: Path) -> str:
    """Reduce a path to a posix-style path relative to the scan root.

    Both the tool's output and the ground truth CSV pass through this,
    so Windows backslashes and absolute prefixes cannot cause spurious
    mismatches.
    """
    resolved = Path(file_path).resolve()
    try:
        relative = resolved.relative_to(root.resolve())
    except ValueError:
        relative = resolved
    return relative.as_posix().lower()

def normalize_key_path(file_path: str) -> str:
    """Reduce any path to its bare filename, lowercased.

    Corpus files are flat, so the filename alone identifies the file,
    independent of absolute vs. relative form, slash direction, or the
    working directory. This avoids filesystem resolution entirely.
    """
    return Path(file_path).name.lower()


def load_ground_truth(csv_path: Path, root: Path) -> Set[Key]:
    """Read the labelled ground truth into a set of composite keys."""
    expected: Set[Key] = set()

    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)

        required = {"file", "line", "smell_type"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            sys.exit(f"Ground truth is missing column(s): {', '.join(sorted(missing))}")

        for row_number, row in enumerate(reader, start=2):
            if not row.get("file", "").strip():
                continue  # tolerate trailing blank rows from Excel

            try:
                line = int(row["line"])
            except (TypeError, ValueError):
                sys.exit(f"Row {row_number}: line '{row.get('line')}' is not an integer.")

            key = (
                normalize_key_path(row["file"].strip()),
                line,
                row["smell_type"].strip(),
            )
            if key in expected:
                print(f"Warning: duplicate ground truth row {row_number}: {key}")
            expected.add(key)

    return expected



def collect_detections(root: Path) -> Set[Key]:
    """Run the detectors over the corpus and return their findings as keys."""
    scanner = TestSmellScanner([SleepyTestDetector()])
    report = scanner.scan_path(str(root))

    return {
        (normalize_key_path(result.file), result.line, result.smell_type)
        for result in report.results
    }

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
    for path, line, smell_type in sorted(keys):
        print(f"  {path}:{line}  [{smell_type}]")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate detector output against a ground truth CSV."
    )
    parser.add_argument("root", help="Directory of labelled test files to scan.")
    parser.add_argument("ground_truth", help="Path to the ground truth CSV.")
    args = parser.parse_args()

    root = Path(args.root)
    csv_path = Path(args.ground_truth)

    if not root.is_dir():
        sys.exit(f"Corpus directory not found: {root}")
    if not csv_path.is_file():
        sys.exit(f"Ground truth file not found: {csv_path}")

    expected = load_ground_truth(csv_path, root)
    detected = collect_detections(root)

    true_positives = detected & expected
    false_positives = detected - expected
    false_negatives = expected - detected

    metrics = compute_metrics(
        len(true_positives), len(false_positives), len(false_negatives)
    )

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

    print_keys("False positives (detected, not in ground truth)", false_positives)
    print_keys("False negatives (in ground truth, not detected)", false_negatives)


if __name__ == "__main__":
    main()