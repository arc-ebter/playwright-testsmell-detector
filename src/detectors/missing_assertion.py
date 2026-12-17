"""Missing Assertion detector.

Connects the pipeline:  tokenizer -> block_extractor -> assertion_rules (classify)
and turns every test without an assertion into a DetectionResult.
"""

import sys
from typing import List, Tuple

import esprima

from assertion_rules import classify_test, read_file_facts
from block_extractor import extract_file
from detectors.base import BaseDetector
from models import DetectionResult


# Severity follows certainty: MA1 is certain, MA3 may have its assertion in another file.
SEVERITY = {"MA1_NO_CHECK": "high", "MA2_WEAK_CHECK": "medium", "MA3_HIDDEN_CHECK": "low"}

MESSAGES = {
    "actions_only": "no assertion; only actions",
    "empty_body": "no assertion; the test body is empty",
    "wait": "no assertion; only a wait ({detail}) could fail the test",
    "screenshot": "no assertion; a screenshot is saved but never compared",
    "expect_no_matcher": "expect(...) has no matcher",
    "external_call": "no assertion in this file; {detail}() is defined in another file and may assert",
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

        facts = read_file_facts(tokens)                  # once per file
        results: List[DetectionResult] = []
        for test in tests:
            verdict = classify_test(tokens, test, facts)
            if verdict.evidence:
                continue                                 # the test has an assertion
            message = MESSAGES[verdict.pattern].format(detail=verdict.detail)
            results.append(
                DetectionResult(
                    file=file_path,
                    line=test.line,
                    smell_type=self.get_smell_type(),
                    severity=SEVERITY[verdict.category],
                    message=f"{verdict.category} ({verdict.pattern}): {message}",
                    code_snippet=f"{test.kind}('{test.title}')",
                    pattern_type=verdict.category,
                )
            )
        return results
