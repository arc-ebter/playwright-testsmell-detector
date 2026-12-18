"""Missing Assertion rules (definition v2).

A test is smelly when its body contains no assertion. classify_test() returns
None for a test with an assertion, otherwise the pattern that describes it.
Only the names in the test body are read; helper functions are never opened.
"""

import re
from typing import List, Optional, Set

from block_extractor import body_range
from tokenizer import Token

# Methods whose callback runs in the browser page. Used by Long Test and Redundant Print.
BROWSER_METHODS = {"evaluate", "evaluateAll", "evaluateHandle", "$eval", "$$eval", "addInitScript"}

# Names that state a check: expect, verifyHome, assert_total. Not checkout: a small letter follows.
ASSERTION_NAME = re.compile(r"(?i:expect|verify|assert|check|validate|should|ensure)(?![a-z])")

# Waits for a condition. They can fail, but do not state the expected result.
WAIT_METHODS = {"waitForURL", "waitForSelector", "waitForResponse", "waitForFunction", "waitFor"}

CATEGORY = {
    "wait": "MA2_WEAK_CHECK",
    "screenshot": "MA2_WEAK_CHECK",
    "empty_body": "MA1_NO_CHECK",
    "actions_only": "MA1_NO_CHECK",
}


def has_assertion(tokens: List[Token], start: int, end: int) -> bool:
    """Does tokens[start:end] contain an assertion? (definition v2, section 5)"""
    for k in range(start, end - 1):
        name, following = tokens[k].value, tokens[k + 1].value
        if tokens[k].type == "Keyword" and name == "throw":
            return True                                  # throw new Error(...)
        if tokens[k].type != "Identifier":
            continue
        if name in ("expect", "assert") and following == ".":
            return True                                  # expect.soft(...), assert.equal(...)
        if name == "check" and tokens[k - 1].value in (".", "?."):
            continue                                     # checkbox.check() ticks a box
        if following == "(" and ASSERTION_NAME.match(name):
            return True                                  # expect(...), verifyHome(...)
    return False


def called_methods(tokens: List[Token], start: int, end: int) -> Set[str]:
    """Names of all methods called in tokens[start:end]:  page.goto('/')  ->  {'goto'}"""
    return {tokens[k].value for k in range(start, end - 1)
            if tokens[k - 1].value in (".", "?.") and tokens[k + 1].value == "("}


def classify_test(tokens: List[Token], test) -> Optional[str]:
    """None if the test has an assertion, otherwise its pattern (a key of CATEGORY)."""
    start, end = body_range(tokens, test)
    if has_assertion(tokens, start, end):
        return None
    methods = called_methods(tokens, start, end)
    if methods & WAIT_METHODS:
        return "wait"
    if "screenshot" in methods:
        return "screenshot"
    return "empty_body" if start == end else "actions_only"
