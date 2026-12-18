"""Validate detector output against a ground truth CSV.

Computes Precision, Recall and F1 by comparing detections against
manually labelled ground truth.

  python validate.py <corpus> <csv>                           Sleepy Test (default)
  python validate.py <corpus> <csv> --smell fragile_locator   Fragile Locator, stage (b)
  python validate.py <corpus> <csv> --smell missing_assertion Missing Assertion, stage (b)
  python validate.py <corpus> <csv> --smell long_test         Long Test, stage (b), see below
  python validate.py <corpus> <csv> --smell redundant_print   Redundant Print, stage (b)
  python validate.py <corpus> <csv> --extraction              Fragile Locator, stage (a)
  python validate.py <corpus> <csv> --blocks                  Test blocks, stage (a)
  python validate.py <corpus> <csv> --hooks                   Hooks, stage (a)

Detections are matched on the composite key (normalized_path, line, smell_type).
Stage (a) checks that every locator, test or hook is found, so it matches on
(normalized_path, line). --blocks also compares title, kind, skipped and
end_line; --hooks compares name and end_line. An empty end_line in the ground
truth is not compared.

The test-block and hook CSVs are shared by several corpora. --blocks and
--hooks therefore ignore the rows of files that are not in the corpus folder,
and say how many were ignored.

Long Test is a metric smell: its ground truth holds the counts of every test,
not a list of findings. --smell long_test therefore reports how exact the
counts are, precision / recall at the threshold, and how the number of
findings changes with other thresholds (definition v1, section 9).

Known limitation: two detections on the same line (e.g. two test declarations
or two locators written on one line) share one key, so only one of them is
compared. The script warns when this happens; adding the column to the key
is the planned fix.
"""

import sys
import csv
import argparse
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from scanner import TestSmellScanner
from detectors.sleepy_test import SleepyTestDetector

SMELLS = ["sleepy_test", "fragile_locator", "missing_assertion", "long_test", "redundant_print"]

# A finding is identified by (path, line, smell_type); in stage (a) by (path, line).
Key = Tuple

# Columns the ground truth CSV must have in each mode.
REQUIRED_COLUMNS = {
    "smell": {"file", "line", "smell_type"},
    "extraction": {"file", "line"},
    "blocks": {"file", "line", "title", "kind", "skipped", "end_line"},
    "hooks": {"file", "line", "name", "end_line"},
    "metric": {"file", "line", "end_line", "code_lines", "browser_lines", "steps"},
}

# Fields compared for matched tests and hooks, besides end_line.
BLOCK_FIELDS = {
    "blocks": ["title", "kind", "skipped"],
    "hooks": ["name"],
}

# Long Test: the measured numbers, and the thresholds of the sensitivity table.
COUNT_FIELDS = ["code_lines", "browser_lines", "steps"]
SENSITIVITY_THRESHOLDS = [20, 30, 41, 50]
SHORT_TEST_LIMIT = 20    # a test that was too short to count by hand cannot have more code lines

REPORT_TITLES = {
    "blocks": "Validation Report: test block extraction, stage (a)",
    "hooks": "Validation Report: hook extraction, stage (a)",
    "extraction": "Validation Report: locator extraction, stage (a)",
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

    mode is 'smell' (stage b), 'extraction', 'blocks' or 'hooks' (stage a),
    or 'metric' (Long Test, stage b).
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


def only_corpus_files(expected: Dict[Key, dict], root: Path) -> Dict[Key, dict]:
    """Drop the ground truth rows of files that are not in the corpus folder."""
    present = {normalize_key_path(str(path)) for path in root.rglob("*.js")}
    kept = {key: row for key, row in expected.items() if key[0] in present}
    ignored = len(expected) - len(kept)
    if ignored:
        files = {key[0] for key in expected} - present
        print(f"Note: {ignored} ground truth row(s) ignored, their {len(files)} file(s) are not in {root}")
    return kept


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

    All others are imported only when asked for, so validating Sleepy Test
    still works on a machine without esprima installed.
    """
    if smell == "fragile_locator":
        from detectors.fragile_locator import FragileLocatorDetector
        return FragileLocatorDetector()
    if smell == "missing_assertion":
        from detectors.missing_assertion import MissingAssertionDetector
        return MissingAssertionDetector()
    if smell == "long_test":
        from detectors.long_test import LongTestDetector
        return LongTestDetector()
    if smell == "redundant_print":
        from detectors.redundant_print import RedundantPrintDetector
        return RedundantPrintDetector()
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


def collect_test_blocks(root: Path) -> Dict[Key, Dict[str, str]]:
    """Stage (a) for test blocks: {key: fields}, written as in the CSV."""
    from block_extractor import extract_path
    tests, _ = extract_path(str(root))
    return keyed(
        ((normalize_key_path(t.file), t.line),
         {"title": t.title.strip(), "kind": t.kind,
          "skipped": "Yes" if t.skipped else "No", "end_line": str(t.end_line)})
        for t in tests
    )


def collect_hooks(root: Path) -> Dict[Key, Dict[str, str]]:
    """Stage (a) for hooks: {key: fields}, written as in the CSV."""
    from block_extractor import extract_path
    _, hooks = extract_path(str(root))
    return keyed(
        ((normalize_key_path(h.file), h.line), {"name": h.name, "end_line": str(h.end_line)})
        for h in hooks
    )


def print_field_accuracy(fields: List[str], matched: set, expected: Dict[Key, dict],
                         detected: Dict[Key, Dict[str, str]]) -> None:
    """For matched tests or hooks, do these fields agree with the ground truth?

    Rows where the ground truth is empty for all of the fields are not compared.
    """
    compared, wrong = 0, []
    for key in sorted(matched):
        truth = [(expected[key][field] or "").strip() for field in fields]
        if not any(truth):
            continue
        compared += 1
        found = [detected[key][field] for field in fields]
        if truth != found:
            wrong.append((key, truth, found))
    print(f"  Correct {', '.join(fields)}: {compared - len(wrong)} of {compared}")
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


def print_scores(expected: set, detected: set) -> None:
    """TP, FP, FN, precision, recall and F1 of two sets of keys."""
    tp, fp, fn = len(expected & detected), len(detected - expected), len(expected - detected)
    metrics = compute_metrics(tp, fp, fn)
    print(f"  Ground truth entries: {len(expected)}")
    print(f"  Detections:           {len(detected)}")
    print(f"  True positives  (TP): {tp}")
    print(f"  False positives (FP): {fp}")
    print(f"  False negatives (FN): {fn}")
    print()
    print(f"  Precision: {metrics['precision']:.3f}")
    print(f"  Recall:    {metrics['recall']:.3f}")
    print(f"  F1:        {metrics['f1']:.3f}")


# ---------------------------------------------------------------------------
# Long Test: metric validation
# ---------------------------------------------------------------------------

def collect_measurements(root: Path) -> Dict[Key, Dict[str, int]]:
    """Every test of the corpus with its end_line and counts, long or not."""
    from block_extractor import extract_file
    from long_test_rules import measure_test
    pairs = []
    for path in sorted(root.rglob("*.js")):
        tokens, tests, _ = extract_file(str(path))
        for test in tests:
            counts = measure_test(tokens, test)
            pairs.append(((normalize_key_path(str(path)), test.line),
                          {"end_line": test.end_line, "code_lines": counts.code_lines,
                           "browser_lines": counts.browser_lines, "steps": counts.steps}))
    return keyed(pairs)


def print_exactness(field: str, keys: List[Key], truth: Dict[Key, Dict[str, int]],
                    measured: Dict[Key, Dict[str, int]]) -> None:
    """Exact-match rate and mean absolute error of one number, then every difference."""
    if not keys:
        return
    errors = {key: abs(measured[key][field] - truth[key][field]) for key in keys}
    exact = sum(1 for error in errors.values() if error == 0)
    mean_error = sum(errors.values()) / len(keys)
    print(f"  {field:<14} {exact} of {len(keys)} exact ({exact / len(keys):.3f}), "
          f"mean absolute error {mean_error:.3f}")
    for key in keys:
        if errors[key]:
            print(f"    {key[0]}:{key[1]}  detected {measured[key][field]}, ground truth {truth[key][field]}")


def count_findings(counts: Iterable[Dict[str, int]], threshold: int) -> Tuple[int, int, int]:
    """Findings above a threshold: (all lines, browser lines excluded, tests with steps excluded)."""
    counts = list(counts)
    return (
        sum(1 for c in counts if c["code_lines"] > threshold),
        sum(1 for c in counts if c["code_lines"] - c["browser_lines"] > threshold),
        sum(1 for c in counts if c["code_lines"] > threshold and c["steps"] == 0),
    )


def validate_long_test(root: Path, csv_path: Path) -> None:
    """The three parts of the Long Test validation plan (definition v1, section 9)."""
    from long_test_rules import THRESHOLD

    rows = only_corpus_files(load_ground_truth(csv_path, "metric"), root)
    measured = collect_measurements(root)
    matched = sorted(set(rows) & set(measured))
    # Numbers of the ground truth; the counts are missing for tests that were not counted by hand.
    truth = {key: {field: int(row[field]) for field in ["end_line"] + COUNT_FIELDS if row[field]}
             for key, row in rows.items()}
    counted = [key for key in matched if "code_lines" in truth[key]]
    short = [key for key in matched if "code_lines" not in truth[key]]

    print("Validation Report: long_test, stage (b)")
    print(f"  Tests: {len(rows)} in the ground truth, {len(measured)} found, {len(matched)} matched")
    print_keys("Tests found, not in ground truth", set(measured) - set(rows))
    print_keys("Tests in ground truth, not found", set(rows) - set(measured))

    print("\n1. Measured numbers")
    print_exactness("end_line", matched, truth, measured)
    for field in COUNT_FIELDS:
        print_exactness(field, counted, truth, measured)
    too_long = [key for key in short if measured[key]["code_lines"] > SHORT_TEST_LIMIT]
    print(f"  short tests    {len(short) - len(too_long)} of {len(short)} "
          f"with at most {SHORT_TEST_LIMIT} code lines (not counted by hand)")
    for key in too_long:
        print(f"    {key[0]}:{key[1]}  detected {measured[key]['code_lines']}")

    print(f"\n2. Findings (more than {THRESHOLD} code lines)")
    expected = {key + ("long_test",) for key in rows if truth[key].get("code_lines", 0) > THRESHOLD}
    detected = set(collect_detections(root, "long_test"))
    print_scores(expected, detected)
    print_keys("False positives (detected, not in ground truth)", detected - expected)
    print_keys("False negatives (in ground truth, not detected)", expected - detected)

    print("\n3. Sensitivity: number of findings, detected / ground truth")
    print(f"  {'code lines':<12}{'all lines':>12}{'no browser':>12}{'no steps':>12}")
    labelled = [counts for counts in truth.values() if "code_lines" in counts]
    for threshold in SENSITIVITY_THRESHOLDS:
        pairs = zip(count_findings(measured.values(), threshold), count_findings(labelled, threshold))
        cells = "".join(f"{f'{found} / {wanted}':>12}" for found, wanted in pairs)
        print(f"  {f'> {threshold}':<12}{cells}")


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
    stage_a.add_argument("--hooks", action="store_true",
                         help="Stage (a): check that every catalogued hook is found.")
    args = parser.parse_args()
    mode = ("blocks" if args.blocks else "hooks" if args.hooks
            else "extraction" if args.extraction else "smell")

    root = Path(args.root)
    csv_path = Path(args.ground_truth)

    if not root.is_dir():
        sys.exit(f"Corpus directory not found: {root}")
    if not csv_path.is_file():
        sys.exit(f"Ground truth file not found: {csv_path}")

    if mode == "smell" and args.smell == "long_test":
        validate_long_test(root, csv_path)
        return

    expected = load_ground_truth(csv_path, mode)
    if mode in BLOCK_FIELDS:
        expected = only_corpus_files(expected, root)
    if mode == "blocks":
        detected = collect_test_blocks(root)
    elif mode == "hooks":
        detected = collect_hooks(root)
    elif mode == "extraction":
        detected = collect_locators(root)
    else:
        detected = collect_detections(root, args.smell)

    true_positives = set(detected) & set(expected)
    false_positives = set(detected) - set(expected)
    false_negatives = set(expected) - set(detected)

    if mode in REPORT_TITLES:
        print(REPORT_TITLES[mode])
    elif args.smell in ("fragile_locator", "missing_assertion", "redundant_print"):
        print(f"Validation Report: {args.smell}, stage (b)")
    else:
        print("Validation Report")
    print_scores(set(expected), set(detected))

    if mode in BLOCK_FIELDS:
        print()
        print_field_accuracy(BLOCK_FIELDS[mode], true_positives, expected, detected)
        print_field_accuracy(["end_line"], true_positives, expected, detected)
    elif mode == "smell":
        print_category_accuracy(true_positives, expected, detected)

    print_keys("False positives (detected, not in ground truth)", false_positives)
    print_keys("False negatives (in ground truth, not detected)", false_negatives)


if __name__ == "__main__":
    main()