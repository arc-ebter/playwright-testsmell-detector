from abc import ABC, abstractmethod
from typing import List
from models import DetectionResult


class BaseDetector(ABC):
    """Abstract base class that defines the contract every detector must follow."""

    @abstractmethod
    def scan(self, file_path: str) -> List[DetectionResult]:
        """Scan a single file and return a list of detected smells."""
        ...


    @abstractmethod
    def get_smell_type(self) -> str:
        """Return the smell type identifier, e.g. 'sleepy_test'."""
        ...