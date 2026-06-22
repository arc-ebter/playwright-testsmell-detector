from dataclasses import dataclass, field
from typing import List, Dict

@dataclass
class DetectionResult:
    file: str
    line: int
    smell_type: str
    severity: str
    message: str
    code_snippet: str
    pattern_type: str

@dataclass
class ScanReport:
    scanned_files: int = 0
    total_smells_found: int = 0
    smells_by_type: Dict[str, int] = field(default_factory=dict)
    results: List[DetectionResult] = field(default_factory=list)
    execution_time: float = 0.0