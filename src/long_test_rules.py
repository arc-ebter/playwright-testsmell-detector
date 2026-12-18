"""Count the lines of one test body and judge them (Long Test definition v1, R1-R5, R8, R9).

The detector and the validation use measure_test(), which returns three numbers:
  code_lines     lines of the body that contain code
  browser_lines  those of them that hold only code running in the browser
  steps          number of test.step(...) calls

Comments never have to be removed: esprima does not return them as tokens, so
a line contains code exactly when at least one token covers it.
"""

from dataclasses import dataclass
from typing import List, Optional, Set

from assertion_rules import BROWSER_METHODS
from block_extractor import body_range, first_function, read_call
from locator_extractor import find_closing, split_arguments
from tokenizer import Token, last_line

THRESHOLD = 30      # R8: a Long Test has more code lines than this (JNose)
HIGH_ABOVE = 50     # R9: severity is high above this, medium up to it


@dataclass
class Counts:
    """The measurements of one test."""
    code_lines: int
    browser_lines: int
    steps: int


def covered_lines(tokens: List[Token]) -> Set[int]:
    """Every line that at least one of these tokens covers.

    Only a template string (or a string continued with a backslash) covers more
    than one line; its inner lines count too, even when they are blank.
    """
    lines: Set[int] = set()
    for token in tokens:
        lines.update(range(token.line, last_line(token) + 1))
    return lines


def code_line_numbers(tokens: List[Token], test) -> Set[int]:
    """R1, R2: the lines of a test body that contain code."""
    start, end = body_range(tokens, test)
    lines = covered_lines(tokens[start:end])
    if tokens[test.body_start].value == "{":
        # Block body: code sharing a line with the body's { or } is not counted.
        lines -= {tokens[test.body_start].line, tokens[test.body_end].line}
    return lines


def callback_lines(tokens: List[Token], open_index: int) -> Set[int]:
    """R4: lines holding only callback-body code, for the call whose '(' is at open_index."""
    close_index = find_closing(tokens, open_index)
    args = split_arguments(tokens, open_index + 1, close_index)
    body = first_function(tokens, args)
    if body is None:
        return set()                                   # addInitScript({ path }), evaluate(fn)
    first, last = body                                 # indices of { and }, or of the expression's ends
    lines = covered_lines(tokens[first:last + 1])
    if tokens[first].value == "{":
        return lines - {tokens[first].line, tokens[last].line}
    return lines - {tokens[open_index].line, tokens[close_index].line}


def browser_line_numbers(tokens: List[Token], test) -> Set[int]:
    """R4: the browser lines of a test. A set, so nested callbacks count each line once."""
    start, end = body_range(tokens, test)
    lines: Set[int] = set()
    for k in range(start + 1, end - 1):
        if (tokens[k].value in BROWSER_METHODS and tokens[k - 1].value in (".", "?.")
                and tokens[k + 1].value == "("):
            lines |= callback_lines(tokens, k + 1)
    return lines & code_line_numbers(tokens, test)     # always a subset of the code lines


def count_steps(tokens: List[Token], test) -> int:
    """R5: the number of test.step(...) calls in a test body, nested ones included."""
    start, end = body_range(tokens, test)
    calls = [read_call(tokens, k) for k in range(start, end)]
    return sum(1 for call in calls if call is not None and call[0] == ["step"])


def measure_test(tokens: List[Token], test) -> Counts:
    """All three measurements of one test."""
    return Counts(
        code_lines=len(code_line_numbers(tokens, test)),
        browser_lines=len(browser_line_numbers(tokens, test)),
        steps=count_steps(tokens, test),
    )


def severity(code_lines: int) -> Optional[str]:
    """R8, R9: 'medium', 'high', or None when the test is not a Long Test."""
    if code_lines <= THRESHOLD:
        return None
    return "high" if code_lines > HIGH_ABOVE else "medium"
