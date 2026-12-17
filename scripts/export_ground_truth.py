"""Export the ground-truth CSVs from a frozen catalogue (xlsx).

The catalogue is the only source of truth; the CSVs are derived views that
validate.py reads, and can be regenerated at any time (decision 10).

  --smell fragile_locator (default), catalogue v47:
    groundTruthLocatorExtraction.csv  every catalogued locator, all labels (stage a)
    groundTruthFragileLocator.csv     locators fragile within the implemented scope (stage b)

    The catalogue labels all eight mechanisms. The detector implements a subset
    (fragile_rules.PRECEDENCE). A row is in-scope fragile if its 'Mechanisms present'
    contains an implemented mechanism; its category is the first of them in
    precedence order. This is derived, never relabelled.

  --smell missing_assertion, catalogue v3 (sheet 'tests'):
    groundTruthTestBlocks.csv         every test declaration (stage a). Shared by all
                                      smells that label tests: rows of the files in this
                                      catalogue are replaced, rows of other files are kept.
    groundTruthMissingAssertion.csv   the tests with missing_assertion = Yes (stage b)

Before writing anything the catalogue is checked. Every problem is listed and
the export stops; values are never corrected silently.

Usage:
    python scripts/export_ground_truth.py <catalogue.xlsx> [output_folder] [--smell NAME]
"""

import argparse
import csv
import sys
from pathlib import Path
from typing import List, Tuple

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

# Allowed values in the Missing Assertion catalogue (definition v1.3).
TEST_KINDS = {"test", "test.only", "test.skip", "test.fixme", "test.fail", "test.fail.only"}
YES_NO = {"Yes", "No"}
MA_PATTERNS = {
    "MA1_NO_CHECK": {"actions_only", "empty_body"},
    "MA2_WEAK_CHECK": {"wait", "screenshot", "expect_no_matcher"},
    "MA3_HIDDEN_CHECK": {"external_call"},
}
EVIDENCE_CODES = {"E1_EXPECT", "E2_SAME_FILE_HELPER", "E3_NAMED_HELPER", "E4_OTHER_ASSERTION"}
TEST_BLOCK_COLUMNS = ["file", "line", "title", "kind", "skipped"]


# ---------------------------------------------------------------------------
# Reading and checking
# ---------------------------------------------------------------------------

def read_sheet(workbook, name: str) -> list:
    """Rows of a sheet as dictionaries keyed by the header row."""
    rows = list(workbook[name].iter_rows(values_only=True))
    header = [str(cell).strip() if cell is not None else "" for cell in rows[0]]
    return [dict(zip(header, row)) for row in rows[1:]]


def text(value) -> str:
    return "" if value is None else str(value).strip()


def whole_line(value, where: str, problems: List[str]) -> int:
    """The line number as an int; a problem is recorded if it is not a whole number >= 1."""
    number = None
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and value.is_integer():
        number = int(value)
    elif isinstance(value, str) and value.strip().isdigit():
        number = int(value.strip())
    if number is None or number < 1:
        problems.append(f"{where}: line {value!r} is not a whole number >= 1")
        return 0
    return number


def check_unique(keys: List[Tuple[str, int]], problems: List[str]) -> None:
    """Record every (file, line) that occurs more than once."""
    seen = set()
    for key in keys:
        if key in seen:
            problems.append(f"{key[0]}:{key[1]}: duplicate (file, line)")
        seen.add(key)


def stop_if_problems(problems: List[str], catalogue: str) -> None:
    if problems:
        print(f"{catalogue}: {len(problems)} problem(s), nothing written:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        sys.exit(1)


def write_csv(path: Path, header: List[str], rows: List[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


# ---------------------------------------------------------------------------
# Fragile Locator (catalogue v47)
# ---------------------------------------------------------------------------

def export_fragile_locator(workbook, out: Path, catalogue: str) -> None:
    from fragile_rules import CATEGORY_NAMES, dominant_mechanism

    files = {text(r["File ID"]): text(r["File name"]) for r in read_sheet(workbook, "Files")
             if text(r.get("File ID")).startswith("F-")}
    rows = [r for r in read_sheet(workbook, "Catalogue") if text(r.get("File ID")).startswith("F-")]

    problems: List[str] = []
    lines = [whole_line(r["Line"], f"{files.get(text(r['File ID']), text(r['File ID']))}", problems)
             for r in rows]
    check_unique([(files[text(r["File ID"])], line) for r, line in zip(rows, lines)], problems)
    stop_if_problems(problems, catalogue)

    extraction_rows, fragile_rows = [], []
    for r, line in zip(rows, lines):
        name = files[text(r["File ID"])]
        extraction_rows.append([
            name, line, " ".join(text(r["Locator expression (verbatim)"]).split()),
            text(r["Category"]), text(r["Secondary category"]),
            text(r["Fragile?"]), text(r["Mechanisms present"]),
        ])
        dominant = dominant_mechanism(text(r["Mechanisms present"]).split(";"))
        if dominant:
            fragile_rows.append([name, line, "fragile_locator", CATEGORY_NAMES[dominant]])

    extraction = out / "groundTruthLocatorExtraction.csv"
    fragile = out / "groundTruthFragileLocator.csv"
    write_csv(extraction, ["file", "line", "expression", "category", "secondary", "fragile", "mechanisms"],
              extraction_rows)
    write_csv(fragile, ["file", "line", "smell_type", "category"], fragile_rows)
    print(f"{extraction}: {len(extraction_rows)} locators")
    print(f"{fragile}: {len(fragile_rows)} fragile locators within the implemented scope")


# ---------------------------------------------------------------------------
# Missing Assertion (catalogue v3)
# ---------------------------------------------------------------------------

def check_test_row(r: dict, where: str, problems: List[str]) -> None:
    """Allowed values and the category / pattern / evidence rules of one catalogue row."""
    kind, skipped, smelly = text(r["kind"]), text(r["skipped"]), text(r["missing_assertion"])
    category, pattern, evidence = text(r["category"]), text(r["pattern"]), text(r["evidence"])
    if not text(r["title"]):
        problems.append(f"{where}: empty title")
    if kind not in TEST_KINDS:
        problems.append(f"{where}: kind {kind!r} not in {sorted(TEST_KINDS)}")
    if skipped not in YES_NO:
        problems.append(f"{where}: skipped {skipped!r} is not Yes or No")
    if smelly == "Yes":
        if category not in MA_PATTERNS:
            problems.append(f"{where}: category {category!r} not in {sorted(MA_PATTERNS)}")
        elif pattern not in MA_PATTERNS[category]:
            problems.append(f"{where}: pattern {pattern!r} does not belong to {category}")
        if evidence != "none":
            problems.append(f"{where}: smelly test has evidence {evidence!r} (expected 'none')")
    elif smelly == "No":
        if category != "none" or pattern != "none":
            problems.append(f"{where}: test with an assertion has category {category!r} / pattern {pattern!r}")
        if evidence not in EVIDENCE_CODES:
            problems.append(f"{where}: evidence {evidence!r} not in {sorted(EVIDENCE_CODES)}")
    else:
        problems.append(f"{where}: missing_assertion {smelly!r} is not Yes or No")
    if text(r["notes"]).upper().startswith("UNSURE"):
        problems.append(f"{where}: note still starts with UNSURE")


def merge_test_blocks(path: Path, new_rows: List[list]) -> Tuple[List[list], int]:
    """Rows of other catalogues already in the shared CSV, followed by this catalogue's rows."""
    files_here = {row[0] for row in new_rows}
    kept: List[list] = []
    if path.is_file():
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader, None)
            if header and header != TEST_BLOCK_COLUMNS:
                sys.exit(f"{path}: unexpected header {header}; expected {TEST_BLOCK_COLUMNS}")
            kept = [row for row in reader if row and row[0] not in files_here]
    return kept + new_rows, len(kept)


def export_missing_assertion(workbook, out: Path, catalogue: str) -> None:
    rows = [r for r in read_sheet(workbook, "tests") if text(r.get("file"))]

    problems: List[str] = []
    lines = []
    for r in rows:
        line = whole_line(r["line"], text(r["file"]), problems)
        lines.append(line)
        check_test_row(r, f"{text(r['file'])}:{line or r['line']}", problems)
    check_unique([(text(r["file"]), line) for r, line in zip(rows, lines)], problems)
    stop_if_problems(problems, catalogue)

    block_rows = [[text(r["file"]), line, text(r["title"]), text(r["kind"]), text(r["skipped"])]
                  for r, line in zip(rows, lines)]
    positive_rows = sorted(
        [[text(r["file"]), line, "missing_assertion", text(r["category"])]
         for r, line in zip(rows, lines) if text(r["missing_assertion"]) == "Yes"],
        key=lambda row: (row[0], row[1]))

    blocks = out / "groundTruthTestBlocks.csv"
    merged, kept = merge_test_blocks(blocks, block_rows)
    positives = out / "groundTruthMissingAssertion.csv"
    write_csv(blocks, TEST_BLOCK_COLUMNS, merged)
    write_csv(positives, ["file", "line", "smell_type", "category"], positive_rows)
    print(f"{blocks}: {len(block_rows)} tests from this catalogue, {kept} kept from other catalogues")
    print(f"{positives}: {len(positive_rows)} tests without an assertion")


# ---------------------------------------------------------------------------

EXPORTERS = {"fragile_locator": export_fragile_locator, "missing_assertion": export_missing_assertion}


def main() -> None:
    parser = argparse.ArgumentParser(description="Export ground-truth CSVs from a catalogue.")
    parser.add_argument("catalogue", help="catalogue workbook (.xlsx)")
    parser.add_argument("output", nargs="?", default="ground_truth", help="output folder (default: ground_truth)")
    parser.add_argument("--smell", choices=sorted(EXPORTERS), default="fragile_locator",
                        help="which catalogue this is (default: fragile_locator)")
    args = parser.parse_args()

    catalogue = Path(args.catalogue)
    if not catalogue.is_file():
        sys.exit(f"Catalogue not found: {catalogue}")
    workbook = load_workbook(catalogue, read_only=True, data_only=True)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    EXPORTERS[args.smell](workbook, out, catalogue.name)


if __name__ == "__main__":
    main()
