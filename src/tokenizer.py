"""Turn JavaScript source code into a flat list of tokens.

Uses the esprima tokenizer rather than the parser: the tokenizer only
splits the code into words and symbols, so it accepts newer syntax
(optional chaining, optional catch binding) that the parser rejects.
Comments are not returned as tokens.
"""

import re
from dataclasses import dataclass
from typing import List

import esprima


@dataclass
class Token:
    type: str    # 'Identifier', 'Punctuator', 'String', 'Template', 'Numeric', ...
    value: str   # the exact text of the token in the original source
    line: int    # 1-based line number
    column: int  # 0-based column on that line
    start: int   # character offset of the first character
    end: int     # character offset just after the last character


def last_line(token: Token) -> int:
    """The line a token ends on. Differs from token.line only for a multi-line
    template string (or a string continued with a backslash)."""
    return token.line + token.value.count("\n")


# A number written with separators, e.g. 90_000 or 1_000_000.
# The lookbehind stops matches inside names such as row_1_2.
NUMERIC_SEPARATOR = re.compile(r"(?<![\w$.])\d+(?:_\d+)+")


def patch_numeric_separators(code: str) -> str:
    """Replace each '_' inside a numeric literal with '0'.

    esprima predates ES2021 and rejects 90_000. Swapping '_' for '0'
    keeps every character at the same offset, so line numbers and
    positions stay exact. The patched text is only used to find token
    boundaries; token values are always read from the original code.
    """
    return NUMERIC_SEPARATOR.sub(lambda m: m.group().replace("_", "0"), code)


def tokenize(code: str) -> List[Token]:
    """Return the tokens of a JavaScript source string, in source order."""
    try:
        raw_tokens = esprima.tokenize(code, {"loc": True, "range": True})
    except esprima.Error:
        patched = patch_numeric_separators(code)
        raw_tokens = esprima.tokenize(patched, {"loc": True, "range": True})

    tokens: List[Token] = []
    for raw in raw_tokens:
        start, end = raw.range
        tokens.append(
            Token(
                type=raw.type,
                value=code[start:end],
                line=raw.loc.start.line,
                column=raw.loc.start.column,
                start=start,
                end=end,
            )
        )
    return tokens
