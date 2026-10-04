"""Check locator_extractor.py.

Part 1: a few small snippets with known answers.
Part 2: extraction recall/precision against the catalogue of all locators.

Usage:
    python tests/check_extractor.py <corpus_dir> [ground_truth_csv]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from helpers import load_truth, read_arguments, row_key
from locator_extractor import extract_code, extract_path


def check_snippets() -> None:
    code = "\n".join([
        "const SEL = '#save';",                                           # 1 stored selector (used below)
        "const rows = page.locator('table tr');",                         # 2 row, rows is a variable
        "await page.getByTestId('a').locator('button').first().click();", # 3 one chain = one row
        "await rows.nth(0).click();",                                     # 4 variable + literal position
        "const n = await rows.count();",                                  # 5 no row
        "await page.click(SEL);",                                         # 6 no row (SEL logged at line 1)
        "await page.getByText(name);",                                    # 7 getBy* is always a row
        "await page.locator(`tool-${id}`).click();",                      # 8 template kept as written
        "await page.locator('a' + b).click();",                           # 9 unresolved, no row
        "await rows.nth(i).click();",                                     # 10 nothing literal, no row
    ])
    rows, unresolved = extract_code(code)
    found = [(r.line, r.root_kind) for r in rows]
    expected = [(1, "stored_selector"), (2, "page"), (3, "page"),
                (4, "locator_var"), (7, "page"), (8, "page")]
    assert found == expected, f"snippet rows differ:\n  found    {found}\n  expected {expected}"
    assert [u.line for u in unresolved] == [9], unresolved
    assert rows[1].var_usages == ["count"], rows[1].var_usages
    assert rows[3].inherited_steps[0].selector == "table tr"
    print("Snippet checks: OK")


def main() -> None:
    corpus, truth_path = read_arguments("Check locator_extractor.py against the catalogue.")

    check_snippets()

    occurrences, unresolved = extract_path(str(corpus))
    detected = {row_key(o.file, o.line): o for o in occurrences}
    truth = {key: row["expression"] for key, row in load_truth(truth_path).items()}

    tp = set(truth) & set(detected)
    fn = set(truth) - set(detected)
    fp = set(detected) - set(truth)
    recall = len(tp) / len(truth)
    precision = len(tp) / len(detected)

    print(f"\nGround truth rows: {len(truth)}   Extracted rows: {len(detected)}")
    print(f"  Matched (TP):  {len(tp)}")
    print(f"  Missed (FN):   {len(fn)}")
    print(f"  Extra (FP):    {len(fp)}")
    print(f"  Recall {recall:.4f}   Precision {precision:.4f}")
    print(f"  Unresolved references: {len(unresolved)}")

    kinds = {}
    for o in detected.values():
        kinds[o.root_kind] = kinds.get(o.root_kind, 0) + 1
    print("  By root:", kinds)

    for title, keys in (("Missed", fn), ("Extra", fp)):
        if keys:
            print(f"\n{title}:")
            for key in sorted(keys):
                text = truth[key] if key in truth else " ".join(detected[key].expression.split())
                print(f"  {key[0]}:{key[1]}  {text[:100]}")

    def squeeze(text: str) -> str:
        return "".join(text.split())                   # compare without whitespace

    different = [k for k in sorted(tp) if squeeze(detected[k].expression) != squeeze(truth[k])]
    print(f"\nExpression text identical to the catalogue (ignoring whitespace): {len(tp) - len(different)} of {len(tp)}")
    for key in different:
        print(f"  {key[0]}:{key[1]}\n    catalogue: {truth[key][:100]}\n    extractor: {' '.join(detected[key].expression.split())[:100]}")


if __name__ == "__main__":
    main()
