"""Fragile Locator detector.

Connects the pipeline:  tokenizer -> locator_extractor -> selector_parser ->
fragile_rules (classify)  and turns every fragile locator into a DetectionResult.
"""

import sys
from typing import List, Tuple

import esprima

from detectors.base import BaseDetector
from fragile_rules import classify
from locator_extractor import extract_file
from models import DetectionResult


class FragileLocatorDetector(BaseDetector):
    """Detects locators that depend on position, layout, styling or generated values."""

    def __init__(self) -> None:
        self.skipped_files: List[Tuple[str, str]] = []   # (file, reason) for files esprima cannot read

    def get_smell_type(self) -> str:
        return "fragile_locator"

    def scan(self, file_path: str) -> List[DetectionResult]:
        try:
            rows, _ = extract_file(file_path)
        except (esprima.Error, UnicodeDecodeError) as error:
            # Decision 7: skip the file, say so, and let the scan continue.
            reason = str(error).splitlines()[0]
            self.skipped_files.append((file_path, reason))
            print(f"Warning: fragile_locator skipped {file_path}: {reason}", file=sys.stderr)
            return []

        results: List[DetectionResult] = []
        for row in rows:
            verdict = classify(row)
            if verdict is None:
                continue                                    # robust locator
            dominant = next(iter(verdict.mechanisms))
            results.append(
                DetectionResult(
                    file=file_path,
                    line=row.line,
                    smell_type=self.get_smell_type(),
                    severity=verdict.severity,
                    message=f"{verdict.category}: {verdict.mechanisms[dominant]}",
                    code_snippet=" ".join(row.expression.split()),
                    pattern_type=verdict.category,
                )
            )
        return results
