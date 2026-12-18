"""Check assertion_rules.py (Missing Assertion definition v2).

Part 1: small hand-written tests, one per rule, plus the known limitations.
Part 2 (optional): every test of the corpus against the catalogue.

Usage:
    python tests/check_assertion_rules.py [corpus_dir catalogue_xlsx]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from assertion_rules import CATEGORY, classify_test
from block_extractor import extract_code, extract_file

# (test body, expected result). None means: the test has an assertion.
RULES = [
    ("await expect(title).toBeVisible();", None),
    ("await expect.soft(title).toBeVisible();", None),
    ("assert.equal(status, 200);", None),
    ("await verifyHome(page);", None),
    ("await Verify(page);", None),                          # capital letters do not matter
    ("await cartPage.expectTotal(5);", None),
    ("if (!ok) throw new Error('no title');", None),
    ("await page.goto('/'); await page.waitForTimeout(500);", "actions_only"),
    ("await page.checkout();", "actions_only"),             # checkout is not 'check'
    ("await checkbox.check();", "actions_only"),            # ticks a box
    ("await openMenu(page);", "actions_only"),              # was MA3 in v1.3
    ("await page.screenshot(); await page.waitForURL('/a');", "wait"),   # wait before screenshot
    ("await page.screenshot({ path: 'a.png' });", "screenshot"),
    ("// expect(title).toBeVisible();\n", "empty_body"),    # a comment is no evidence
]

# Definition v2, section 6: here the detector is known to be wrong.
LIMITATIONS = [
    ("await softExpect(title).toBeVisible();", "actions_only"),          # false positive: alias
    ("await findSimilar(page);", "actions_only"),                        # false positive: helper asserts
    ("equal(status, 200);", "actions_only"),                             # false positive: imported name
    ("expect(title);", None),                                            # false negative: no matcher
    ("await page.evaluate(() => { expect(1).toBe(1); });", None),        # false negative: browser code
    ("console.assert(ok);", None),                                       # false negative: only prints
]


def check_bodies(name: str, cases: list) -> None:
    for body, expected in cases:
        tokens, tests, _ = extract_code("test('t', async ({ page }) => {" + body + "});")
        found = classify_test(tokens, tests[0])
        assert found == expected, f"{body!r}: found {found}, expected {expected}"
    print(f"{name}: {len(cases)} of {len(cases)} OK")


def check_corpus(corpus: Path, catalogue: Path) -> None:
    from openpyxl import load_workbook
    rows = {}
    sheet = load_workbook(catalogue, data_only=True)["tests"]
    header = [cell.value for cell in sheet[1]]
    for values in sheet.iter_rows(min_row=2, values_only=True):
        if values[0]:
            row = dict(zip(header, values))
            smelly = row["missing_assertion"] == "Yes"
            rows[(row["file"], int(row["line"]))] = (row["category"], row["pattern"]) if smelly else None

    found = {}
    for file in sorted(corpus.glob("*.js")):
        tokens, tests, _ = extract_file(str(file))
        for test in tests:
            pattern = classify_test(tokens, test)
            found[(file.name, test.line)] = (CATEGORY[pattern], pattern) if pattern else None

    different = [key for key in sorted(set(rows) | set(found))
                 if rows.get(key, "missing") != found.get(key, "missing")]
    for key in different:
        print(f"  {key[0]}:{key[1]}  found {found.get(key, 'missing')}, catalogue {rows.get(key, 'missing')}")
    print(f"Corpus: {len(rows) - len(different)} of {len(rows)} tests agree with the catalogue")
    assert not different


if __name__ == "__main__":
    check_bodies("Rules", RULES)
    check_bodies("Known limitations", LIMITATIONS)
    if len(sys.argv) == 3:
        check_corpus(Path(sys.argv[1]), Path(sys.argv[2]))
