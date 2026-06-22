import time
from pathlib import Path
from typing import List

from models import DetectionResult, ScanReport
from detectors.base import BaseDetector

class TestSmellScanner:
    """Runs a set of detectors over files and collects the results."""

    def __init__(self, detectors: List[BaseDetector]):
        self.detectors = detectors

    def scan_file(self, file_path: str) -> List[DetectionResult]:
        results: List[DetectionResult] = []
        for detector in self.detectors:
            results.extend(detector.scan(file_path))
        return results
    
    def scan_path(self, path: str) -> ScanReport:
        start_time = time.perf_counter()

        target = Path(path)
        if target.is_file():
            files = [target]
        else:
            files = sorted(target.rglob("*.js"))

        all_results: List[DetectionResult] = []
        for file in files:
            all_results.extend(self.scan_file(str(file)))
            
        smells_by_type: dict = {}
        for result in all_results:
            smells_by_type[result.smell_type] = smells_by_type.get(result.smell_type, 0) + 1

        execution_time = time.perf_counter() - start_time

        return ScanReport(
            scanned_files=len(files),
            total_smells_found=len(all_results),
            smells_by_type=smells_by_type,
            results=all_results,
            execution_time=execution_time,
        )