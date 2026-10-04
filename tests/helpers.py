"""Shared helpers for the check scripts in this folder."""

import argparse
import csv
from pathlib import Path
from typing import Dict, Optional, Tuple

from fragile_rules import CATEGORY_NAMES, dominant_mechanism

DEFAULT_TRUTH = Path("ground_truth") / "groundTruthLocatorExtraction.csv"

Key = Tuple[str, int]   # (file name in lower case, line)


def read_arguments(description: str, needs_truth: bool = True) -> Tuple[Path, Optional[Path]]:
    """Read <corpus_dir> [ground_truth_csv] from the command line, with a usage message."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("corpus", help="folder with the Fragile Locator test files")
    if needs_truth:
        parser.add_argument("truth", nargs="?", default=str(DEFAULT_TRUTH),
                            help=f"ground truth CSV (default: {DEFAULT_TRUTH})")
    args = parser.parse_args()

    corpus = Path(args.corpus)
    if not corpus.is_dir():
        parser.error(f"corpus folder not found: {corpus}")
    truth = Path(args.truth) if needs_truth else None
    if truth is not None and not truth.is_file():
        parser.error(f"ground truth file not found: {truth}")
    return corpus, truth


def row_key(file_path: str, line) -> Key:
    """Identify a row by bare file name and line, as validate.py does."""
    return Path(file_path).name.lower(), int(line)


def load_truth(csv_path: Path) -> Dict[Key, dict]:
    """Ground truth CSV -> {(file, line): row}."""
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        return {row_key(row["file"], row["line"]): row for row in csv.DictReader(handle)}


def scoped_category(row: dict) -> Optional[str]:
    """Category of a catalogue row within the implemented scope, or None if not fragile there."""
    dominant = dominant_mechanism(row["mechanisms"].split(";"))
    return CATEGORY_NAMES[dominant] if dominant else None
