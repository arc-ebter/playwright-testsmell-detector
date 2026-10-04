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

from fragile_rules import PRECEDENCE, RULES, classify, find_mechanisms
from helpers import load_truth, read_arguments, row_key, scoped_category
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

    "F5": ("""\
await page.locator('.sc-fyXIqh').click();
await page.locator('.sc-ibashp.bllble').click();
await page.locator('.css-1d8n9bt > .css-ackcql').click();
await page.locator('div.BYM4Nd').click();
await page.locator('.sc-block-modal__title').click();
await page.locator('.btn-primary').click();
const cards = page.locator('.sc-bSFBcf.ckYgto');
await cards.first().click();
await cards.locator('h3').click();
await page.locator("//div[contains(@class,'sc-jCWzJg')]").click();
await page.locator('.scrollElement').click();
await page.locator('.Button_primary__3xYz1').click();
await page.locator('.jss123').click();
await page.locator('.makeStyles-root-12').click();
await page.locator('.card__title').click();
""", {1, 2, 3, 4, 7, 8, 10, 12, 13, 14}),
    # 5: hand-written sc- class (several segments); 6, 11: ordinary names;
    # 8: no selector of its own, so judged by cards' selector; 9: its own selector h3 is not generated;
    # 12-14: CSS Modules and JSS (from tool documentation); 15: BEM name, not a hash

    "F2": ("""\
await page.locator('#keypad-41 > ul > button > span').click();
await page.locator('.agent-action-bar .btn').click();
await page.locator('#stats-content tbody > tr').click();
await page.locator("//div[contains(@class,'modal-body')]//div[2]//input").fill(x);
await page.locator('xpath=..').click();
await card.locator('xpath=ancestor::div[contains(@class,"x")][1]').click();
await page.locator('p:has-text("Mermaid") + * svg').click();
await page.locator('div:has(> div:text-is("TIME"))').click();
await page.locator('label:has-text("Type") + select').click();
await page.locator('xpath=/html/body/div[2]').click();
await page.locator('select#sf-period > option').click();
await page.locator('nav a').click();
const panel = page.locator('.panel > div');
await panel.first().click();
""", {1, 4, 5, 7, 8, 10, 13, 14}),
    # 2, 12: descendant search from a named anchor (decision 12); 3, 11: structure fixed by HTML
    # (decision 10); 6: ancestor search (decision 17); 9: a sibling step is F3, not F2;
    # 14: judged by panel's selector
}


def check_snippets() -> None:
    for code, (source, expected_lines) in SNIPPETS.items():
        if code not in RULES:
            continue
        rows, _ = extract_code(source)
        found = {row.line for row in rows if RULES[code](row) is not None}
        assert found == expected_lines, f"{code}: expected lines {sorted(expected_lines)}, found {sorted(found)}"
    print(f"Snippet checks: OK ({', '.join(c for c in SNIPPETS if c in RULES)})")


CLASSIFY_SNIPPET = """\
await page.locator('div:nth-child(7) > .css-ackcql').click();
await page.locator('.css-1d8n9bt > .css-ackcql').click();
await page.locator('#ember102').click();
await page.getByRole('button', { name: 'Save' }).click();
await page.getByRole('option').first().click();
"""
# line -> (category, severity, mechanisms in precedence order); None = not fragile
CLASSIFY_EXPECTED = {
    1: ("F3_POSITIONAL_SEL", "high", ["F3", "F2", "F5"]),   # position beats hierarchy and presentation
    2: ("F2_CSS_XPATH_CHAIN", "medium", ["F2", "F5"]),      # hierarchy beats presentation
    3: None,                                                 # F6 (dynamic ID) is not implemented
    4: None,                                                 # robust (R1)
    5: ("F4_POSITIONAL_API", "high", ["F4"]),                # F8 is not implemented
}


def check_classification_snippet() -> None:
    assert set(RULES) == set(PRECEDENCE), "every rule needs a place in PRECEDENCE"
    rows, _ = extract_code(CLASSIFY_SNIPPET)
    for row in rows:
        result = classify(row)
        found = (result.category, result.severity, list(result.mechanisms)) if result else None
        assert found == CLASSIFY_EXPECTED[row.line], f"line {row.line}: {found}"
    print("Classification checks: OK")


def report_classification(results: dict, truth: dict) -> None:
    """Fragile yes/no and dominant category within the implemented scope (preview of stage b)."""
    tp = fp = fn = tn = right = 0
    wrong = []
    for key, (row, _) in results.items():
        verdict = classify(row)
        expected = scoped_category(truth[key])
        if verdict and expected:
            tp += 1
            if verdict.category == expected:
                right += 1
            else:
                wrong.append(f"category {verdict.category} vs {expected}: {key[0]}:{key[1]}")
        elif verdict:
            fp += 1
            wrong.append(f"extra {verdict.category}: {key[0]}:{key[1]}")
        elif expected:
            fn += 1
            wrong.append(f"missed {expected}: {key[0]}:{key[1]}")
        else:
            tn += 1
    print(f"\nFragile yes/no: TP {tp}  FP {fp}  FN {fn}  TN {tn}   "
          f"P {tp / (tp + fp):.3f}  R {tp / (tp + fn):.3f}")
    print(f"Dominant category correct: {right} of {tp}")
    for line in wrong:
        print("   ", line)


def main() -> None:
    corpus, csv_path = read_arguments("Check the mechanism rules against the catalogue.")

    check_snippets()
    check_classification_snippet()

    truth = load_truth(csv_path)
    labels = {key: set(row["mechanisms"].split(";")) for key, row in truth.items()}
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

    report_classification(results, truth)


if __name__ == "__main__":
    main()
