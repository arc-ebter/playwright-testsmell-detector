"""Check assertion_rules.py, module 2 (reading one test body).

Part 1: a synthetic test file with known answers.
Part 2 (optional): totals over a corpus folder.

Usage:
    python tests/check_body_scan.py [corpus_dir]
"""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from assertion_rules import browser_code, custom_fixtures, expect_kind, find_calls
from block_extractor import body_range, extract_code, extract_file

SAMPLE = """\
test('one', async ({ page, openPage, todo: list }, testInfo) => {
  const { page: p2 } = await openPage();
  await page.locator('#a').first().click();
  await rows[0].hover();
  await detail.header.clickIndex(2);
  const r = await new AxeBuilder({ page }).analyze();
  const po = new pages.LoginPage(page);
  await expect(page.getByRole('heading')).toBeVisible();
  await expect.poll(() => count()).toBe(3);
  expect(page.locator('h1'));
  await expect(badge).not.toHaveText('x');
  await softCheck(page).toBeVisible();
  const n = await page.evaluate(() => { expect(1).toBe(1); return compute(); });
  'a,b'.split(',');
});
"""

# (name, root, member) in source order; compute() and the expect inside evaluate are skipped.
EXPECTED_CALLS = [
    ("openPage", "openPage", False),
    ("locator", "page", True), ("first", "page", True), ("click", "page", True),
    ("hover", "rows", True),
    ("clickIndex", "detail", True),
    ("analyze", "AxeBuilder", True),
    ("expect", "expect", False), ("getByRole", "page", True), ("toBeVisible", "expect", True),
    ("poll", "expect", True), ("count", "count", False), ("toBe", "expect", True),
    ("expect", "expect", False), ("locator", "page", True),
    ("expect", "expect", False), ("toHaveText", "expect", True),
    ("softCheck", "softCheck", False), ("toBeVisible", "softCheck", True),
    ("evaluate", "page", True),
    ("split", None, True),
]


def check_sample() -> None:
    tokens, tests, _ = extract_code(SAMPLE)
    test = tests[0]
    start, end = body_range(tokens, test)
    skip = browser_code(tokens, start, end)
    calls = find_calls(tokens, start, end, skip)

    found = [(c.name, c.root, c.member) for c in calls]
    assert found == EXPECTED_CALLS, "calls differ:\n  " + "\n  ".join(
        f"{'ok ' if f == e else 'XX '}{f}  expected {e}" for f, e in zip(found, EXPECTED_CALLS)) + \
        f"\n  found {len(found)}, expected {len(EXPECTED_CALLS)}"

    assert custom_fixtures(tokens, test) == {"openPage", "list"}, custom_fixtures(tokens, test)

    kinds = [(tokens[c.index].line, expect_kind(tokens, c, {"expect", "softCheck"})) for c in calls]
    kinds = [k for k in kinds if k[1] is not None]
    assert kinds == [(8, "matcher"), (9, "matcher"), (10, "no_matcher"), (11, "matcher"), (12, "matcher")], kinds
    print("Sample checks: OK")


def show_corpus(corpus: Path) -> None:
    totals = Counter()
    fixtures = Counter()
    for file in sorted(corpus.glob("*.js")):
        tokens, tests, _ = extract_file(str(file))
        for test in tests:
            start, end = body_range(tokens, test)
            skip = browser_code(tokens, start, end)
            totals["tokens in browser code"] += len(skip)
            for call in find_calls(tokens, start, end, skip):
                totals["calls"] += 1
                kind = expect_kind(tokens, call, {"expect"})
                if kind:
                    totals[f"expect {kind}"] += 1
            for name in custom_fixtures(tokens, test):
                fixtures[f"{file.name}: {name}"] += 1
    print(f"\nCorpus {corpus}")
    for key in sorted(totals):
        print(f"  {key:24} {totals[key]}")
    print(f"  custom fixtures          {dict(fixtures) or '-'}")


if __name__ == "__main__":
    check_sample()
    if len(sys.argv) > 1:
        show_corpus(Path(sys.argv[1]))
