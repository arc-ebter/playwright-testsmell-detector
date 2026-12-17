"""Check assertion_rules.py, module 3 (judging one test).

Part 1: synthetic tests for the cases the real corpus lacks (E3, E4, aliases,
        helper chains, recursion, expect without matcher, empty body ...).
Part 2 (optional): every test of the corpus against the catalogue: evidence
        code for the 139 negatives, category and pattern for the 14 positives.

Usage:
    python tests/check_assertion_rules.py [corpus_dir catalogue_xlsx]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from assertion_rules import classify_test, read_file_facts
from block_extractor import extract_code, extract_file

SAMPLE = """\
import { test, expect } from '@playwright/test';
import assert from 'node:assert';
import { verifyCart, stubApi, openMenu } from './helpers';
import { CartPage } from './pages/cart';
const softExpect = expect.configure({ soft: true });
const shot = (page) => page.screenshot();
async function verifyHeading(page) { await expect(page.locator('h1')).toBeVisible(); }
async function verifyHome(page) { await verifyHeading(page); }
async function loopA(page) { await loopB(page); }
async function loopB(page) { await loopA(page); }

test('e1 alias', async ({ page }) => { await softExpect(page.locator('a')).toBeVisible(); });
test('e2 chain', async ({ page }) => { await verifyHome(page); });
test('e3 named helper', async ({ page }) => { await verifyCart(page); });
test('e4 throw', async ({ page }) => { if (!(await page.title())) throw new Error('no title'); });
test('e4 assert', async ({ page }) => { assert.equal(await page.title(), 'Shop'); });
test('expect in evaluate', async ({ page }) => { await page.evaluate(() => expect(1).toBe(1)); });
test('recursion', async ({ page }) => { await loopA(page); });
test('ma3 fixture', async ({ page, cartPage }) => { await cartPage.open(); });
test('ma3 page object', async ({ page }) => { const cart = new CartPage(page); await cart.addItem(); await page.waitForURL('/cart'); });
test('setup only', async ({ page }) => { await stubApi(page); await page.goto('/'); });
test('no matcher', async ({ page }) => { expect(page.locator('a')); await page.waitForURL('/x'); });
test('wait beats screenshot', async ({ page }) => { await page.waitForSelector('#a'); await shot(page); await page.screenshot(); });
test('screenshot', async ({ page }) => { await page.screenshot({ path: 'a.png' }); });
test('actions', async ({ page }) => { await page.goto('/'); await page.waitForTimeout(500); });
test('empty', async () => {
  // await expect(page).toHaveTitle('x');
});
test('ma3 open prefix', async ({ page }) => { await openMenu(page); });
"""

EXPECTED = {
    "e1 alias": ("E1_EXPECT", None, None),
    "e2 chain": ("E2_SAME_FILE_HELPER", None, None),
    "e3 named helper": ("E3_NAMED_HELPER", None, None),
    "e4 throw": ("E4_OTHER_ASSERTION", None, None),
    "e4 assert": ("E4_OTHER_ASSERTION", None, None),
    "expect in evaluate": (None, "MA1_NO_CHECK", "actions_only"),
    "recursion": (None, "MA1_NO_CHECK", "actions_only"),
    "ma3 fixture": (None, "MA3_HIDDEN_CHECK", "external_call"),
    "ma3 page object": (None, "MA3_HIDDEN_CHECK", "external_call"),
    "setup only": (None, "MA1_NO_CHECK", "actions_only"),
    "no matcher": (None, "MA2_WEAK_CHECK", "expect_no_matcher"),
    "wait beats screenshot": (None, "MA2_WEAK_CHECK", "wait"),
    "screenshot": (None, "MA2_WEAK_CHECK", "screenshot"),
    "actions": (None, "MA1_NO_CHECK", "actions_only"),
    "empty": (None, "MA1_NO_CHECK", "empty_body"),
    "ma3 open prefix": (None, "MA3_HIDDEN_CHECK", "external_call"),
}


def check_sample() -> None:
    tokens, tests, _ = extract_code(SAMPLE)
    facts = read_file_facts(tokens)
    problems = 0
    for test in tests:
        v = classify_test(tokens, test, facts)
        found = (v.evidence, v.category, v.pattern)
        if found != EXPECTED[test.title]:
            print(f"  {test.title}: found {found}, expected {EXPECTED[test.title]}")
            problems += 1
    assert len(tests) == len(EXPECTED), len(tests)
    assert problems == 0, f"{problems} sample test(s) differ"
    print("Sample checks: OK")


def check_corpus(corpus: Path, catalogue: Path) -> None:
    from openpyxl import load_workbook
    sheet = load_workbook(catalogue, data_only=True)["tests"]
    header = [cell.value for cell in sheet[1]]
    rows = {}
    for values in sheet.iter_rows(min_row=2, values_only=True):
        if values[0]:
            row = dict(zip(header, values))
            rows[(row["file"], int(row["line"]))] = row

    found_keys = set()
    differences = []
    for file in sorted(corpus.glob("*.js")):
        tokens, tests, _ = extract_file(str(file))
        facts = read_file_facts(tokens)
        for test in tests:
            key = (file.name, test.line)
            found_keys.add(key)
            row = rows.get(key)
            if row is None:
                differences.append(f"{file.name}:{test.line} not in catalogue")
                continue
            v = classify_test(tokens, test, facts)
            if row["missing_assertion"] == "Yes":
                truth, found = (row["category"], row["pattern"]), (v.category, v.pattern)
            else:
                truth, found = row["evidence"], v.evidence
            if truth != found:
                differences.append(f"{file.name}:{test.line}  found {found}, catalogue {truth}  ({v.detail})")
    for key in sorted(set(rows) - found_keys):
        differences.append(f"{key[0]}:{key[1]} in catalogue, not found")

    positives = sum(1 for r in rows.values() if r["missing_assertion"] == "Yes")
    print(f"\nCatalogue rows: {len(rows)} ({positives} positive)   Tests judged: {len(found_keys)}")
    print(f"Agree with catalogue: {len(rows) - len(differences)} of {len(rows)}")
    for line in differences:
        print(f"  {line}")


if __name__ == "__main__":
    check_sample()
    if len(sys.argv) == 3:
        check_corpus(Path(sys.argv[1]), Path(sys.argv[2]))
