"""Missing Assertion detector.

Connects the pipeline:  tokenizer -> block_extractor -> assertion_rules (classify)
and turns every test without an assertion into a DetectionResult.
"""

import sys
from typing import List, Tuple

import esprima

from assertion_rules import CATEGORY, classify_test
from block_extractor import extract_file
from detectors.base import BaseDetector
from models import DetectionResult


SEVERITY = {"MA1_NO_CHECK": "high", "MA2_WEAK_CHECK": "medium"}

# An assertion may exist in another file, so the report says "visible in this file".
MESSAGES = {
    "actions_only": "only actions",
    "empty_body": "the test body is empty",
    "wait": "only a wait, which does not state the expected result",
    "screenshot": "a screenshot is saved but never compared",
}


class MissingAssertionDetector(BaseDetector):
    """Detects Playwright tests whose body contains no assertion visible in the file."""

    def __init__(self) -> None:
        self.skipped_files: List[Tuple[str, str]] = []   # (file, reason) for files esprima cannot read

    def get_smell_type(self) -> str:
        return "missing_assertion"

    def scan(self, file_path: str) -> List[DetectionResult]:
        try:
            tokens, tests, _ = extract_file(file_path)
        except (esprima.Error, UnicodeDecodeError) as error:
            # Same rule as Fragile Locator: skip the file, say so, and let the scan continue.
            reason = str(error).splitlines()[0]
            self.skipped_files.append((file_path, reason))
            print(f"Warning: missing_assertion skipped {file_path}: {reason}", file=sys.stderr)
            return []

        results: List[DetectionResult] = []
        for test in tests:
            pattern = classify_test(tokens, test)
            if pattern is None:
                continue                                 # the test has an assertion
            category = CATEGORY[pattern]
            results.append(
                DetectionResult(
                    file=file_path,
                    line=test.line,
                    smell_type=self.get_smell_type(),
                    severity=SEVERITY[category],
                    message=f"{category} ({pattern}): no assertion visible in this file; {MESSAGES[pattern]}",
                    code_snippet=f"{test.kind}('{test.title}')",
                    pattern_type=category,
                )
            )
        return results
