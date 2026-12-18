"""Long Test detector.

Connects the pipeline:  tokenizer -> block_extractor -> long_test_rules (measure, severity)
and turns every test with more than 30 code lines into a DetectionResult.
"""

import sys
from typing import List, Tuple

import esprima

from block_extractor import extract_file
from detectors.base import BaseDetector
from long_test_rules import THRESHOLD, measure_test, severity
from models import DetectionResult


class LongTestDetector(BaseDetector):
    """Detects Playwright tests whose body has more than 30 code lines."""

    def __init__(self) -> None:
        self.skipped_files: List[Tuple[str, str]] = []   # (file, reason) for files esprima cannot read

    def get_smell_type(self) -> str:
        return "long_test"

    def scan(self, file_path: str) -> List[DetectionResult]:
        try:
            tokens, tests, _ = extract_file(file_path)
        except (esprima.Error, UnicodeDecodeError) as error:
            # Same rule as the other detectors: skip the file, say so, and let the scan continue.
            reason = str(error).splitlines()[0]
            self.skipped_files.append((file_path, reason))
            print(f"Warning: long_test skipped {file_path}: {reason}", file=sys.stderr)
            return []

        results: List[DetectionResult] = []
        for test in tests:
            counts = measure_test(tokens, test)
            level = severity(counts.code_lines)
            if level is None:
                continue                                 # not longer than the threshold
            results.append(
                DetectionResult(
                    file=file_path,
                    line=test.line,
                    smell_type=self.get_smell_type(),
                    severity=level,
                    message=(f"Test has {counts.code_lines} code lines (threshold {THRESHOLD}), "
                             f"{counts.browser_lines} of them browser code, "
                             f"{counts.steps} test.step blocks"),
                    code_snippet=f"{test.kind}('{test.title}')",
                    pattern_type="VERBOSE_TEST",         # the smell's name in the literature
                )
            )
        return results
