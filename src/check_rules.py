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

    "F6": ("""\
await page.locator('#ember102').click();
await page.fill('#react-select-3-input', 'x');
await page.locator('#react-select-4-option-0').click();
await page.locator('#keypad-41').click();
await page.locator('#entry_216826').fill('x');
await page.locator('[id^="react-select-"]').click();
await page.locator('//input[@id="ember55"]').fill('x');
await page.locator('#store-18').click();
await page.locator('id=ember7').click();
await page.locator('#loginBtn').click();
await page.locator('#mui-123').fill('x');
await page.locator('#headlessui-menu-button-3').click();
await page.locator('[id=":r1:"]').click();
await page.locator('#ui-id-5').click();
await page.locator('#ext-gen123').click();
await page.locator('#ui-panel').click();
""", {1, 2, 3, 7, 9, 11, 12, 13, 14, 15}),
    # 4, 5, 8: numbers in hand-written or data IDs; 6: a prefix test leaves the number out; 10: plain ID;
    # 11-15: MUI, Headless UI, React useId, jQuery UI, Ext JS (from documentation); 16: plain ID

    "F7": ("""\
await page.locator('.btn-primary').click();
await page.locator('.agent-action-bar .btn').filter({ hasText: 'Edit' }).click();
await page.click('button[class="btn btn-lg text-white mt-5"]');
await page.locator('[data-icon="search"][style="color: rgb(54, 54, 54);"]').click();
await page.getByRole('link', { name: '.settings_svg__a{fill:none;stroke:currentColor}' }).click();
await page.locator('.warning-banner').click();
await page.locator('.buy-btn').click();
await page.locator('.sc-block-modal').click();
await page.locator('.page-flex-wrap').click();
await page.locator("//div[contains(@class,'rounded-lg')]").click();
await page.locator('.text-red-400').click();
await page.locator('.cart-item').click();
const lines = page.locator('p.opacity-60');
await lines.first().click();
""", {1, 2, 3, 4, 5, 10, 11, 13, 14}),
    # 6, 7, 8: a style-ish word inside a semantic name (warning banner, buy button, block modal);
    # 9: layout structure belongs to F2; 12: semantic class; 14: judged by lines' selector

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

    "F8": ("""\
await page.getByRole('combobox').selectOption('a');
await page.getByRole('button', { name: 'Save' }).click();
await page.locator('select').selectOption('x');
await page.locator('#keypad-41 > ul > button > span').click();
await page.locator('p[dir="rtl"]').first().textContent();
const items = page.locator('button');
const n = await items.count();
await page.locator('div').filter({ hasText: /^Log Out$/ }).click();
await page.locator('.MuiButtonBase-root').first().click();
await page.waitForSelector('input, button');
await page.evaluate(() => document.querySelector('.wizard-select'));
await page.locator('main').click();
await page.locator('#stats tbody tr').first().click();
const options = page.getByRole('option');
await options.last().click();
await page.locator('div:has(> div:text-is("TIME"))').first().click();
await page.locator('button:has-text("Save")').click();
await page.locator('zero-md').click();
""", {1, 3, 5, 9, 10, 11, 14, 15, 16}),
    # 2: named role; 4: pinned by structure (F2, 6a); 6: used as a collection (decision 11);
    # 8, 17: narrowed by text (decision 16); 12: unique element; 13: rows are addressed as a
    # collection; 18: custom element (6b')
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
    3: ("F6_DYNAMIC_ID", "medium", ["F6"]),
    4: None,                                                 # robust (R1)
    5: ("F4_POSITIONAL_API", "high", ["F4", "F8"]),          # decision 2: F4 with F8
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
    """Fragile yes/no and dominant category against the catalogue (preview of stage b)."""
    tp = fp = fn = tn = right = 0
    wrong = []
    for key, (row, _) in results.items():
        verdict = classify(row)
        fragile = truth[key]["fragile"] == "Yes"
        if verdict and fragile:
            tp += 1
            if verdict.category == truth[key]["category"]:
                right += 1
            else:
                wrong.append(f"category {verdict.category} vs {truth[key]['category']}: {key[0]}:{key[1]}")
        elif verdict:
            fp += 1
            wrong.append(f"extra {verdict.category}: {key[0]}:{key[1]}")
        elif fragile:
            fn += 1
            wrong.append(f"missed {truth[key]['category']}: {key[0]}:{key[1]}")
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
