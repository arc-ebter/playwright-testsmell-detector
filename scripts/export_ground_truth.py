"""Export the ground-truth CSVs from the frozen Fragile Locator catalogue.

The catalogue (xlsx) is the only source of truth; the CSVs are derived views
that validate.py reads, and can be regenerated at any time (decision 10).

Writes:
  groundTruthLocatorExtraction.csv  every catalogued locator, all labels (stage a)
  groundTruthFragileLocator.csv     the locators that are fragile within the
                                    implemented scope (stage b)

The catalogue labels all eight mechanisms. The detector implements a subset
(fragile_rules.PRECEDENCE). A row is in-scope fragile if its 'Mechanisms present'
contains an implemented mechanism; its category is the first of them in
precedence order. This is derived, never relabelled.

Usage:
    python scripts/export_ground_truth.py <catalogue.xlsx> [output_folder]
"""

import csv
import sys
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from fragile_rules import CATEGORY_NAMES, dominant_mechanism


def read_sheet(workbook, name: str) -> list:
    """Rows of a sheet as dictionaries keyed by the header row."""
    rows = list(workbook[name].iter_rows(values_only=True))
    header = [str(cell).strip() if cell is not None else "" for cell in rows[0]]
    return [dict(zip(header, row)) for row in rows[1:]]


def text(value) -> str:
    return "" if value is None else str(value).strip()


def main() -> None:
    if len(sys.argv) not in (2, 3):
        sys.exit("Usage: python scripts/export_ground_truth.py <catalogue.xlsx> [output_folder]")
    workbook = load_workbook(sys.argv[1], read_only=True, data_only=True)
    out = Path(sys.argv[2]) if len(sys.argv) == 3 else Path("ground_truth")
    out.mkdir(parents=True, exist_ok=True)

    files = {text(r["File ID"]): text(r["File name"]) for r in read_sheet(workbook, "Files")
             if text(r.get("File ID")).startswith("F-")}
    rows = [r for r in read_sheet(workbook, "Catalogue") if text(r.get("File ID")).startswith("F-")]

    extraction = out / "groundTruthLocatorExtraction.csv"
    fragile = out / "groundTruthFragileLocator.csv"
    fragile_count = 0
    with extraction.open("w", newline="", encoding="utf-8") as all_file, \
            fragile.open("w", newline="", encoding="utf-8") as fragile_file:
        all_writer = csv.writer(all_file, lineterminator="\n")
        fragile_writer = csv.writer(fragile_file, lineterminator="\n")
        all_writer.writerow(["file", "line", "expression", "category", "secondary", "fragile", "mechanisms"])
        fragile_writer.writerow(["file", "line", "smell_type", "category"])
        for r in rows:
            name, line = files[text(r["File ID"])], int(float(r["Line"]))
            all_writer.writerow([
                name, line, " ".join(text(r["Locator expression (verbatim)"]).split()),
                text(r["Category"]), text(r["Secondary category"]),
                text(r["Fragile?"]), text(r["Mechanisms present"]),
            ])
            dominant = dominant_mechanism(text(r["Mechanisms present"]).split(";"))
            if dominant:
                fragile_writer.writerow([name, line, "fragile_locator", CATEGORY_NAMES[dominant]])
                fragile_count += 1

    print(f"{extraction}: {len(rows)} locators")
    print(f"{fragile}: {fragile_count} fragile locators within the implemented scope")


if __name__ == "__main__":
    main()
