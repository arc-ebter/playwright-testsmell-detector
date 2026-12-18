"""Check block_extractor.py on the hand-written fixture tests/fixtures/blocks/blocks_synthetic.spec.js.

Every expected value below was written by reading the fixture, not copied
from the extractor's output.

Usage: python tests/check_blocks.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from block_extractor import body_range, body_tokens, extract_file

FIXTURE = ROOT / "tests" / "fixtures" / "blocks" / "blocks_synthetic.spec.js"

# (line, end_line, kind, title, skipped, first body token, last body token); None = empty body
EXPECTED_TESTS = [
    (11, 13, "test",           "block body",             False, "await",  ";"),
    (15, 15, "test",           "expression body",        False, "page",   ")"),
    (17, 17, "test",           "empty body",             False, None,     None),
    (19, 21, "test",           "options after the body", False, "await",  ";"),
    (24, 27, "test.skip",      "declared skip",          True,  "test",   ";"),
    (29, 31, "test.fixme",     "declared fixme",         True,  "await",  ";"),
    (36, 41, "test",           "steps and nesting",      False, "await",  ";"),
    (43, 43, "test.only",      "only",                   False, "await",  ";"),
    (44, 44, "test.fail",      "fail",                   False, "expect", ";"),
    (45, 45, "test.fail.only", "fail only",              False, "expect", ";"),
    (53, 54, "test",           "ends in a template",     False, "`one\ntwo`", "`one\ntwo`"),
]
# Not rows: describe.skip (6), conditional skips (25, 33, 34), test.step (37), test.slow (46).

# (line, end_line, name, first body token, last body token)
EXPECTED_HOOKS = [
    (4,  4,  "beforeAll",  "console", ";"),
    (7,  9,  "beforeEach", "await",   ";"),
    (48, 50, "afterEach",  "console", ";"),
    (51, 51, "afterAll",   "console", ";"),
    (55, 56, "afterAll",   "`one\ntwo`", "`one\ntwo`"),
]


def ends(tokens, block):
    body = body_tokens(tokens, block)
    return (body[0].value, body[-1].value) if body else (None, None)


def compare(label, found, expected) -> int:
    errors = 0
    for row in sorted(set(found) | set(expected)):
        if row not in expected:
            print(f"  {label} unexpected: {row}")
            errors += 1
        elif row not in found:
            print(f"  {label} missing:    {row}")
            errors += 1
    return errors


def main() -> None:
    tokens, tests, hooks = extract_file(str(FIXTURE))

    found_tests = [(t.line, t.end_line, t.kind, t.title, t.skipped) + ends(tokens, t) for t in tests]
    found_hooks = [(h.line, h.end_line, h.name) + ends(tokens, h) for h in hooks]
    errors = compare("test", found_tests, EXPECTED_TESTS) + compare("hook", found_hooks, EXPECTED_HOOKS)

    # The expression body keeps all of its tokens; the empty block has none.
    expression = next(t for t in tests if t.title == "expression body")
    text = " ".join(t.value for t in body_tokens(tokens, expression))
    if text != "page . goto ( '/x' )":
        print(f"  expression body text: {text}")
        errors += 1
    empty = next(t for t in tests if t.title == "empty body")
    start, end = body_range(tokens, empty)
    if start != end:
        print(f"  empty body range: {(start, end)}")
        errors += 1

    print(f"Tests: {len(tests)} of {len(EXPECTED_TESTS)}   Hooks: {len(hooks)} of {len(EXPECTED_HOOKS)}")
    print("Block checks: OK" if errors == 0 else f"Block checks: {errors} problem(s)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()