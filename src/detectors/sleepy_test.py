import re
from pathlib import Path
from typing import List

from detectors.base import BaseDetector
from models import DetectionResult


SLEEPY_PATTERNS = {
    "waitForTimeout": r"page\.waitForTimeout\(",
    "pause": r"page\.pause\(",
    "sleep": r"\bsleep\(\s*\d[\d_]*\s*\)",   # \d[\d_]* also accepts numeric separators: sleep(1_000)
}

def strip_comments(code: str) -> str:
    """Remove JS comments so patterns are not matched inside them.

    Block comments are blanked but newlines are kept, and single-line
    comments are removed unless preceded by ':' (to protect URLs like
    https://). Line numbers are preserved so detections stay accurate.
    """
    def blank_keep_newlines(match: re.Match) -> str:
        return re.sub(r"[^\n]", " ", match.group())

    code = re.sub(r"/\*.*?\*/", blank_keep_newlines, code, flags=re.DOTALL)
    code = re.sub(r"(?<!:)//[^\n]*", "", code)
    return code


class SleepyTestDetector(BaseDetector):
    """Detects hard-coded waits (sleepy tests) in Playwright test files."""

    def get_smell_type(self) -> str:
        return "sleepy_test"
    

    def scan(self, file_path: str) -> List[DetectionResult]:
        results: List[DetectionResult] = []

        raw_code = Path(file_path).read_text(encoding="utf-8")
        code = strip_comments(raw_code)
        lines = raw_code.splitlines()
        for pattern_type, pattern in SLEEPY_PATTERNS.items():
            for match in re.finditer(pattern, code):
                line_number = code[: match.start()].count("\n") + 1
                snippet = lines[line_number - 1].strip()
                results.append(
                    DetectionResult(
                        file=file_path,
                        line=line_number,
                        smell_type=self.get_smell_type(),
                        severity="high",
                        message=f"Hard-coded wait: {pattern_type}",
                        code_snippet=snippet,
                        pattern_type=pattern_type,
                    )
                )

        return results