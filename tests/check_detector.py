"""Check detectors/fragile_locator.py end to end, through the real scanner.

Part 1: a folder with one broken file and one good file (decision 7).
Part 2: the corpus: results, severities, and agreement with the catalogue.

Usage:
    python tests/check_detector.py <corpus_dir> [ground_truth_csv]
"""

import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from detectors.fragile_locator import FragileLocatorDetector
from fragile_rules import SILENT_FAILURES
from helpers import load_truth, read_arguments, row_key, scoped_category
from scanner import TestSmellScanner


def check_skipping() -> None:
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "broken.spec.js").write_text("await page.locator('a'.click(;\n'unclosed", encoding="utf-8")
        Path(folder, "good.spec.js").write_text("await page.locator('li:nth-child(2)').click();\n", encoding="utf-8")
        detector = FragileLocatorDetector()
        report = TestSmellScanner([detector]).scan_path(folder)
        assert len(detector.skipped_files) == 1, detector.skipped_files
        assert Path(detector.skipped_files[0][0]).name == "broken.spec.js"
        assert [(Path(r.file).name, r.line, r.pattern_type) for r in report.results] == [
            ("good.spec.js", 1, "F3_POSITIONAL_SEL")
        ], report.results
    print("Skipping an unreadable file: OK (the warning above is expected)")


def main() -> None:
    corpus, truth_path = read_arguments("Check the Fragile Locator detector end to end.")
    check_skipping()

    detector = FragileLocatorDetector()
    report = TestSmellScanner([detector]).scan_path(str(corpus))
    results = report.results

    assert all(r.smell_type == "fragile_locator" for r in results)
    for r in results:
        expected = "high" if r.pattern_type[:2] in SILENT_FAILURES else "medium"
        assert r.severity == expected, (r.pattern_type, r.severity)
    keys = {row_key(r.file, r.line) for r in results}
    assert len(keys) == len(results), "two results on the same file and line"

    truth = load_truth(truth_path)
    fragile = {key for key, row in truth.items() if scoped_category(row)}
    tp, fp, fn = len(keys & fragile), len(keys - fragile), len(fragile - keys)

    print(f"\nFiles scanned: {report.scanned_files}   Skipped: {len(detector.skipped_files)}   "
          f"Results: {len(results)}")
    print("By category:", dict(Counter(r.pattern_type for r in results).most_common()))
    print("By severity:", dict(Counter(r.severity for r in results)))
    print(f"Against all {len(fragile)} in-scope fragile catalogue rows: TP {tp}  FP {fp}  FN {fn}   "
          f"P {tp / (tp + fp):.3f}  R {tp / (tp + fn):.3f}")
    print("\nFirst three results:")
    for r in results[:3]:
        print(f"  {Path(r.file).name}:{r.line}  [{r.severity.upper()}]  {r.message}\n      {r.code_snippet}")


if __name__ == "__main__":
    main()
