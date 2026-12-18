"""Redundant Print detector.

Connects the pipeline:  tokenizer -> block_extractor -> print_rules (label every call)
and turns every call with an RP label into a DetectionResult.
"""

import sys
from pathlib import Path
from typing import List, Tuple

import esprima

from block_extractor import extract_code
from detectors.base import BaseDetector
from models import DetectionResult
from print_rules import is_smell, label_prints

PLACES = {
    "RP1_TEST_PRINT": "a test body",
    "RP2_HOOK_PRINT": "a hook",
    "RP3_CATCH_PRINT": "a catch block",
}


class RedundantPrintDetector(BaseDetector):
    """Detects console output written by the tests and hooks themselves."""

    def __init__(self) -> None:
        self.skipped_files: List[Tuple[str, str]] = []   # (file, reason) for files esprima cannot read

    def get_smell_type(self) -> str:
        return "redundant_print"

    def scan(self, file_path: str) -> List[DetectionResult]:
        try:
            code = Path(file_path).read_text(encoding="utf-8-sig")
            tokens, tests, hooks = extract_code(code, file_path)
        except (esprima.Error, UnicodeDecodeError) as error:
            # Same rule as the other detectors: skip the file, say so, and let the scan continue.
            reason = str(error).splitlines()[0]
            self.skipped_files.append((file_path, reason))
            print(f"Warning: redundant_print skipped {file_path}: {reason}", file=sys.stderr)
            return []

        source_lines = code.split("\n")
        results: List[DetectionResult] = []
        for call in label_prints(tokens, tests, hooks):
            if not is_smell(call):
                continue                                 # N labels: not a finding
            results.append(
                DetectionResult(
                    file=file_path,
                    line=call.line,
                    smell_type=self.get_smell_type(),
                    severity="low",                      # R8: a print cannot make a test fail
                    message=f"{call.label}: console.{call.method}() in {PLACES[call.label]}",
                    code_snippet=source_lines[call.line - 1].strip(),
                    pattern_type=call.label,
                )
            )
        return results
