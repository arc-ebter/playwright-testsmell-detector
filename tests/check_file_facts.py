"""Check assertion_rules.py, module 1 (facts about the whole file).

Part 1: a synthetic test file with known answers.
Part 2 (optional): print the facts of every file in a corpus folder, for review.

Usage:
    python tests/check_file_facts.py [corpus_dir]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from assertion_rules import read_file_facts
from tokenizer import tokenize

SAMPLE = """\
import { test, expect } from '@playwright/test';
import { NoteDetailPage } from '../pages/note-detail';
import * as api from './helpers/api';
import openPage, { stubBanking as stub } from './helpers/open';
const path = require('node:path');
const { strictEqual } = require('assert');
const { seed, login: signIn } = require('../support');
const { assert } = require('console');
import users from './data/users.json';
const softExpect = expect.configure({ soft: true });

let detail;
function verifyHeading(page) {
  return expect(page.locator('h1')).toBeVisible();
}
const verifyHome = async (page) => { await verifyHeading(page); };
const shot = p => p.screenshot()
const check = function (x) { return x; };
const waitHome = (page) =>
  page.waitForURL('/home')
    .catch(() => {})

test.beforeEach(async ({ page }) => {
  detail = new NoteDetailPage(page);
});
test('a', async ({ page }) => {
  const list = new api.ListPage(page);
  const report = await new api.Audit({ page }).include('main').analyze();
  await verifyHome(page);
});
"""


def body_text(tokens, span) -> str:
    start, end = span
    return " ".join(t.value for t in tokens[start:end])


def check_sample() -> None:
    tokens = tokenize(SAMPLE)
    facts = read_file_facts(tokens)

    expected_helpers = {"NoteDetailPage", "api", "openPage", "stub", "seed", "signIn"}
    assert facts.helpers == expected_helpers, f"helpers: {sorted(facts.helpers)}"
    assert facts.imports["test"] == "@playwright/test" and facts.imports["path"] == "node:path"
    assert facts.imports["assert"] == "console" and facts.imports["users"] == "./data/users.json"
    assert facts.asserters == {"strictEqual"}, f"asserters: {facts.asserters}"
    assert facts.objects == {"detail", "list"}, f"objects: {facts.objects}"   # not 'report'

    assert facts.expect_names == {"expect", "softExpect"}, f"expect names: {facts.expect_names}"

    bodies = {name: body_text(tokens, span) for name, span in facts.functions.items()}
    expected_bodies = {
        "verifyHeading": "return expect ( page . locator ( 'h1' ) ) . toBeVisible ( ) ;",
        "verifyHome": "await verifyHeading ( page ) ;",
        "shot": "p . screenshot ( )",
        "check": "return x ;",
        "waitHome": "page . waitForURL ( '/home' ) . catch ( ( ) => { } )",
    }
    for name, text in expected_bodies.items():
        assert bodies.get(name) == text, f"{name}:\n  found    {bodies.get(name)}\n  expected {text}"
    assert set(bodies) == set(expected_bodies), f"functions: {sorted(bodies)}"
    print("Sample checks: OK")


def show_corpus(corpus: Path) -> None:
    files = sorted(corpus.glob("*.js"))
    print(f"\nFacts for {len(files)} files in {corpus}")
    for file in files:
        tokens = tokenize(file.read_text(encoding="utf-8"))
        facts = read_file_facts(tokens)
        for name, (start, end) in facts.functions.items():
            assert 0 <= start <= end <= len(tokens), (file.name, name, start, end)
        aliases = sorted(facts.expect_names - {"expect"})
        print(f"\n{file.name}")
        print(f"  helpers:   {sorted(facts.helpers) or '-'}")
        print(f"  objects:   {sorted(facts.objects) or '-'}")
        print(f"  asserters: {sorted(facts.asserters) or '-'}   expect aliases: {aliases or '-'}")
        print(f"  functions: {sorted(facts.functions) or '-'}")


if __name__ == "__main__":
    check_sample()
    if len(sys.argv) > 1:
        show_corpus(Path(sys.argv[1]))
