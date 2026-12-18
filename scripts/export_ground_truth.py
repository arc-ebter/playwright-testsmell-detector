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

  --smell long_test, catalogue v1_1 (sheets 'tests' and 'hooks'):
    groundTruthTestBlocks.csv         as above, with end_line filled (stage a)
    groundTruthHookBlocks.csv         every hook with its end_line (stage a)
    groundTruthLongTest.csv           the counts of every test, not only of the long ones
                                      (stage b). Counts are empty for short tests, which
                                      were not counted by hand (raw length < 15).

  --smell redundant_print, catalogue v1 (sheet 'prints'):
    groundTruthRedundantPrint.csv     the console calls with an RP label (stage b). Calls with
                                      an N label are not written: reporting one of them
                                      shows up as a false positive.

Before writing anything the catalogue is checked. Every problem is listed and
the export stops; values are never corrected silently.

Usage:
    python scripts/export_ground_truth.py <catalogue.xlsx> [output_folder] [--smell NAME]
"""

import argparse
import csv
import sys
from pathlib import Path
from typing import Dict, List, Tuple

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
TEST_BLOCK_COLUMNS = ["file", "line", "title", "kind", "skipped", "end_line"]

# Long Test catalogue (definition v1).
HOOK_NAMES = {"beforeEach", "afterEach", "beforeAll", "afterAll"}
COUNT_COLUMNS = ["code_lines", "browser_lines", "steps"]
MIN_COUNTED_LENGTH = 15      # tests with a smaller raw length were not counted by hand

# Redundant Print catalogue (definition v1, section 3).
PRINT_METHODS = {"log", "info", "debug", "warn", "error", "table", "dir", "trace"}
PRINT_LABELS = {"RP1_TEST_PRINT", "RP2_HOOK_PRINT", "RP3_CATCH_PRINT",
                "N1_LISTENER", "N2_BROWSER", "N3_CI_COMMAND", "N4_OUTSIDE"}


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


def whole_number(value, what: str, minimum: int, problems: List[str]) -> int:
    """The value as an int; a problem is recorded if it is not a whole number >= minimum."""
    number = None
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and value.is_integer():
        number = int(value)
    elif isinstance(value, str) and value.strip().isdigit():
        number = int(value.strip())
    if number is None or number < minimum:
        problems.append(f"{what} {value!r} is not a whole number >= {minimum}")
        return 0
    return number


def whole_line(value, where: str, problems: List[str]) -> int:
    """A line number: a whole number >= 1."""
    return whole_number(value, f"{where}: line", 1, problems)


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
# Test blocks (shared by Missing Assertion and Long Test)
# ---------------------------------------------------------------------------

def check_declaration(r: dict, where: str, problems: List[str]) -> None:
    """Title, kind, skipped and notes: the columns every catalogue of tests has."""
    kind, skipped = text(r["kind"]), text(r["skipped"])
    if not text(r["title"]):
        problems.append(f"{where}: empty title")
    if kind not in TEST_KINDS:
        problems.append(f"{where}: kind {kind!r} not in {sorted(TEST_KINDS)}")
    if skipped not in YES_NO:
        problems.append(f"{where}: skipped {skipped!r} is not Yes or No")
    check_not_unsure(r, where, problems)


def check_not_unsure(r: dict, where: str, problems: List[str]) -> None:
    if text(r["notes"]).upper().startswith("UNSURE"):
        problems.append(f"{where}: note still starts with UNSURE")


def read_test_blocks(path: Path) -> List[dict]:
    """Rows of the shared CSV. Files written before end_line existed are accepted."""
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames not in (TEST_BLOCK_COLUMNS, TEST_BLOCK_COLUMNS[:-1]):
            sys.exit(f"{path}: unexpected header {reader.fieldnames}; expected {TEST_BLOCK_COLUMNS}")
        return list(reader)


def write_test_blocks(path: Path, new_rows: List[list]) -> None:
    """Replace the rows of this catalogue's files in the shared CSV and keep all others.

    Only the Long Test catalogue knows end_line. When another catalogue is exported
    again (its rows have an empty end_line), the value already in the CSV is kept.
    Sorting makes the result independent of the order of the exports.
    """
    files_here = {row[0] for row in new_rows}
    known_ends: Dict[Tuple[str, int], str] = {}
    merged: List[list] = []
    kept = 0
    for old in read_test_blocks(path):
        end_line = old.get("end_line") or ""
        if old["file"] in files_here:
            known_ends[(old["file"], int(old["line"]))] = end_line
        else:
            merged.append([old["file"], int(old["line"]), old["title"], old["kind"],
                           old["skipped"], end_line])
            kept += 1
    for row in new_rows:
        end_line = row[5] or known_ends.get((row[0], row[1]), "")
        merged.append(row[:5] + [end_line])
    merged.sort(key=lambda row: (row[0], row[1]))
    write_csv(path, TEST_BLOCK_COLUMNS, merged)
    print(f"{path}: {len(new_rows)} tests from this catalogue, {kept} kept from other catalogues")


# ---------------------------------------------------------------------------
# Missing Assertion (catalogue v3)
# ---------------------------------------------------------------------------

def check_test_row(r: dict, where: str, problems: List[str]) -> None:
    """Allowed values and the category / pattern / evidence rules of one catalogue row."""
    check_declaration(r, where, problems)
    smelly, category = text(r["missing_assertion"]), text(r["category"])
    pattern, evidence = text(r["pattern"]), text(r["evidence"])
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

    block_rows = [[text(r["file"]), line, text(r["title"]), text(r["kind"]), text(r["skipped"]), ""]
                  for r, line in zip(rows, lines)]
    positive_rows = sorted(
        [[text(r["file"]), line, "missing_assertion", text(r["category"])]
         for r, line in zip(rows, lines) if text(r["missing_assertion"]) == "Yes"],
        key=lambda row: (row[0], row[1]))

    positives = out / "groundTruthMissingAssertion.csv"
    write_test_blocks(out / "groundTruthTestBlocks.csv", block_rows)
    write_csv(positives, ["file", "line", "smell_type", "category"], positive_rows)
    print(f"{positives}: {len(positive_rows)} tests without an assertion")


# ---------------------------------------------------------------------------
# Long Test (catalogue v1_1)
# ---------------------------------------------------------------------------

def read_range(r: dict, where: str, problems: List[str]) -> Tuple[int, int]:
    """(line, end_line) of a test or hook row, checked: line <= body_open_line <= end_line."""
    before = len(problems)
    line = whole_line(r["line"], where, problems)
    body_open = whole_number(r["body_open_line"], f"{where}: body_open_line", 1, problems)
    end_line = whole_number(r["end_line"], f"{where}: end_line", 1, problems)
    if len(problems) == before:                 # compare only when all three are numbers
        if body_open < line:
            problems.append(f"{where}: body_open_line {body_open} is before line {line}")
        if end_line < body_open:
            problems.append(f"{where}: end_line {end_line} is before body_open_line {body_open}")
    return line, end_line


def read_counts(r: dict, raw_length: int, where: str, problems: List[str]) -> list:
    """[code_lines, browser_lines, steps], or three empty values for a short test."""
    if raw_length < MIN_COUNTED_LENGTH:
        for name in COUNT_COLUMNS:
            if text(r[name]):
                problems.append(f"{where}: {name} filled, but raw length {raw_length} < {MIN_COUNTED_LENGTH}")
        return ["", "", ""]
    before = len(problems)
    counts = [whole_number(r[name], f"{where}: {name}", 0, problems) for name in COUNT_COLUMNS]
    if len(problems) == before and counts[1] > counts[0]:
        problems.append(f"{where}: browser_lines {counts[1]} > code_lines {counts[0]}")
    return counts


def read_long_test_rows(rows: List[dict], problems: List[str]) -> Tuple[List[list], List[list]]:
    """Check the 'tests' sheet; return the rows for the test-block and the Long Test CSV."""
    block_rows, count_rows = [], []
    for r in rows:
        name = text(r["file"])
        where = f"{name}:{r['line']}"
        line, end_line = read_range(r, where, problems)
        check_declaration(r, where, problems)
        counts = read_counts(r, end_line - line + 1, where, problems) if line and end_line else []
        block_rows.append([name, line, text(r["title"]), text(r["kind"]), text(r["skipped"]), end_line])
        count_rows.append([name, line, end_line] + counts)
    check_unique([(row[0], row[1]) for row in block_rows], problems)
    return block_rows, count_rows


def read_hook_rows(rows: List[dict], problems: List[str]) -> List[list]:
    """Check the 'hooks' sheet; return the rows for the hook CSV."""
    hook_rows = []
    for r in rows:
        where = f"{text(r['file'])}:{r['line']} (hook)"
        line, end_line = read_range(r, where, problems)
        if text(r["name"]) not in HOOK_NAMES:
            problems.append(f"{where}: name {text(r['name'])!r} not in {sorted(HOOK_NAMES)}")
        check_not_unsure(r, where, problems)
        hook_rows.append([text(r["file"]), line, text(r["name"]), end_line])
    check_unique([(row[0], row[1]) for row in hook_rows], problems)
    return hook_rows


def export_long_test(workbook, out: Path, catalogue: str) -> None:
    tests = [r for r in read_sheet(workbook, "tests") if text(r.get("file"))]
    hooks = [r for r in read_sheet(workbook, "hooks") if text(r.get("file"))]

    problems: List[str] = []
    block_rows, count_rows = read_long_test_rows(tests, problems)
    hook_rows = read_hook_rows(hooks, problems)
    stop_if_problems(problems, catalogue)

    counts = out / "groundTruthLongTest.csv"
    hook_blocks = out / "groundTruthHookBlocks.csv"
    write_test_blocks(out / "groundTruthTestBlocks.csv", block_rows)
    write_csv(hook_blocks, ["file", "line", "name", "end_line"],
              sorted(hook_rows, key=lambda row: (row[0], row[1])))
    write_csv(counts, ["file", "line", "end_line"] + COUNT_COLUMNS,
              sorted(count_rows, key=lambda row: (row[0], row[1])))
    counted = sum(1 for row in count_rows if row[3] != "")
    print(f"{hook_blocks}: {len(hook_rows)} hooks")
    print(f"{counts}: {len(count_rows)} tests, {counted} of them counted")


# ---------------------------------------------------------------------------
# Redundant Print (catalogue v1)
# ---------------------------------------------------------------------------

def read_print_rows(rows: List[dict], problems: List[str]) -> List[list]:
    """Check the 'prints' sheet; return [file, line, label] of every console call."""
    print_rows = []
    for r in rows:
        name, method, label = text(r["file"]), text(r["method"]), text(r["label"])
        where = f"{name}:{r['line']}"
        line = whole_line(r["line"], where, problems)
        if method not in PRINT_METHODS:
            problems.append(f"{where}: method {method!r} not in {sorted(PRINT_METHODS)}")
        if label not in PRINT_LABELS:
            problems.append(f"{where}: label {label!r} not in {sorted(PRINT_LABELS)}")
        elif label == "N4_OUTSIDE":
            if text(r["block_line"]):
                problems.append(f"{where}: N4_OUTSIDE must not have a block_line")
        else:
            block_line = whole_number(r["block_line"], f"{where}: block_line", 1, problems)
            if line and block_line > line:
                problems.append(f"{where}: block_line {block_line} is after line {line}")
        check_not_unsure(r, where, problems)
        print_rows.append([name, line, label])
    check_unique([(row[0], row[1]) for row in print_rows], problems)
    return print_rows


def export_redundant_print(workbook, out: Path, catalogue: str) -> None:
    rows = [r for r in read_sheet(workbook, "prints") if text(r.get("file"))]

    problems: List[str] = []
    print_rows = read_print_rows(rows, problems)
    stop_if_problems(problems, catalogue)

    smells = sorted([name, line, "redundant_print", label]
                    for name, line, label in print_rows if label.startswith("RP"))
    path = out / "groundTruthRedundantPrint.csv"
    write_csv(path, ["file", "line", "smell_type", "category"], smells)
    print(f"{path}: {len(smells)} redundant prints, {len(print_rows) - len(smells)} other console calls left out")


# ---------------------------------------------------------------------------

EXPORTERS = {
    "fragile_locator": export_fragile_locator,
    "missing_assertion": export_missing_assertion,
    "long_test": export_long_test,
    "redundant_print": export_redundant_print,
}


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
