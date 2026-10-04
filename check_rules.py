"""Check the mechanism rules in fragile_rules.py.

Part 1: small snippets with known answers.
Part 2: for every rule, compare "mechanism present" with the catalogue's
        'Mechanisms present' column, row by row.

Usage:
    python tests/check_rules.py <corpus_dir> [ground_truth_csv]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from fragile_rules import RULES, find_mechanisms
from helpers import load_truth, read_arguments, row_key
from locator_extractor import extract_code, extract_path

# One snippet per rule: the lines whose row must have that mechanism.
# Every other row in the snippet must NOT have it.
SNIPPETS = {
    "F4": ("""\
const table = page.locator('table').first();
const container = table.locator('xpath=..').first();
await page.getByTestId('x').nth(2).click();
await page.locator('li').nth(i).click();
await page.locator('li').nth(0);
const rows = page.locator('tr');
await rows.nth(1).click();
const parent = rows.locator('xpath=..').first();
await page.locator('body').first().click();
await page.locator('.a').last().click();
""", {1, 3, 5, 7, 8, 10}),
    # 2: redundant after the parent of one element; 4: nth(i); 6: no position; 9: body is unique

    "F3": ("""\
await page.locator('li:nth-child(3)').click();
await page.locator('label:has-text("Type") + select').click();
await page.locator('h2 ~ p').click();
await page.locator('//td/following-sibling::td').click();
await page.locator('ul > li').first().click();
await page.locator('div:has(> span:first-child)').click();
await page.locator('#menu >> nth=1').click();
await page.locator('tr:has-text("Total")').click();
await page.locator('//div[2]/a').click();
await page.evaluate(() => document.querySelector('li:last-child a'));
""", {1, 2, 3, 4, 6, 7, 10}),
    # 5: .first() is F4, not F3; 8: text filter; 9: XPath index is F1, not F3

    "F1": ("""\
await page.locator('xpath=/html/body/div[2]/form/button').click();
await page.locator('//div[@id="main"]//a[3]').click();
await page.locator('(//input[@role="searchbox"])[1]').fill(x);
await card.locator('xpath=ancestor::div[contains(@class,"x")][1]').click();
await page.locator('//button[@type="submit"]').click();
await page.locator('xpath=..').click();
await page.locator('li:nth-child(2)').click();
await page.locator('//tr[last()]').click();
await page.locator('//td/preceding-sibling::td[1]').click();
await page.locator('xpath=//ul/li[position()=2]').click();
""", {1, 2, 3, 8, 10}),
    # 4: [1] on ancestor:: means nearest (decision 17); 5, 6: no index; 7: CSS position is F3;
    # 9: [1] on a reverse axis means nearest
}


def check_snippets() -> None:
    for code, (source, expected_lines) in SNIPPETS.items():
        if code not in RULES:
            continue
        rows, _ = extract_code(source)
        found = {row.line for row in rows if RULES[code](row) is not None}
        assert found == expected_lines, f"{code}: expected lines {sorted(expected_lines)}, found {sorted(found)}"
    print(f"Snippet checks: OK ({', '.join(c for c in SNIPPETS if c in RULES)})")


def main() -> None:
    corpus, csv_path = read_arguments("Check the mechanism rules against the catalogue.")

    check_snippets()

    labels = {key: set(row["mechanisms"].split(";")) for key, row in load_truth(csv_path).items()}
    rows, _ = extract_path(str(corpus))
    results = {}
    for row in rows:
        key = row_key(row.file, row.line)
        if key in labels:
            results[key] = (row, find_mechanisms(row))

    print(f"\nRows compared with the catalogue: {len(results)}")
    for code in RULES:
        tp = fp = fn = tn = 0
        wrong = []
        for key, (row, found) in results.items():
            predicted, expected = code in found, code in labels[key]
            if predicted and expected:
                tp += 1
            elif predicted:
                fp += 1
                wrong.append(("extra", key, row, found))
            elif expected:
                fn += 1
                wrong.append(("missed", key, row, found))
            else:
                tn += 1
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        print(f"  {code}: TP {tp}  FP {fp}  FN {fn}  TN {tn}   P {precision:.3f}  R {recall:.3f}  F1 {f1:.3f}")
        for kind, key, row, found in wrong[:15]:
            print(f"    {kind}: {key[0]}:{key[1]}  {' '.join(row.expression.split())[:90]}")


if __name__ == "__main__":
    main()
