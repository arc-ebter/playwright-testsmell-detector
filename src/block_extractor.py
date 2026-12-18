"""Find every test declaration and every hook in a Playwright test file.

The extractor reads the token list from tokenizer.py and produces one
TestBlock per test declaration and one HookBlock per hook. It does not
judge whether a test is smelly; Missing Assertion, Long Test and Redundant
Print use the body ranges it returns.

What counts as a test declaration (labelling rules, definition v1.2):
  * test(title, fn) and test.only/skip/fixme/fail(title, fn), test.fail.only(title, fn),
    also inside loops; an options object may sit before or after fn
  * NOT: test.describe(...), test.describe.skip(...), test.step(...),
    test.use(...), test.slow(...) (it has no (title, fn) form), hooks, and
    conditional skips such as test.skip(true, 'reason') or
    test.skip(({ browserName }) => ..., 'reason')

Detectors read a body only through body_range() / body_tokens(), never by
slicing body_start/body_end by hand: a block body { ... } and an expression
body (x => expr) store their ranges differently.
"""

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from tokenizer import Token, last_line, tokenize
from locator_extractor import find_closing, split_arguments, unquote


# ---------------------------------------------------------------------------
# What the extractor recognises
# ---------------------------------------------------------------------------

TEST_NAME = "test"     # also when imported from a custom fixtures file
TEST_CHAINS = {"", "only", "skip", "fixme", "fail", "fail.only"}   # what may follow 'test.'
SKIP_MODIFIERS = {"skip", "fixme"}
HOOK_NAMES = {"beforeEach", "afterEach", "beforeAll", "afterAll"}


# ---------------------------------------------------------------------------
# Result objects
# ---------------------------------------------------------------------------

@dataclass
class TestBlock:
    """One test declaration, as counted by the labelling rules."""
    file: str
    line: int            # line of the 'test' token, 1-based
    column: int
    title: str           # string value, or the source text (template, variable)
    kind: str            # 'test', 'test.only', 'test.skip', 'test.fixme', ...
    skipped: bool        # True only for its own test.skip / test.fixme
    body_start: int      # token index of the body's '{', or of an expression body's first token
    body_end: int        # token index of the matching '}', or of an expression body's last token
    end_line: int        # line the body's last token ends on


@dataclass
class HookBlock:
    """One test.beforeEach / afterEach / beforeAll / afterAll call."""
    file: str
    line: int
    column: int
    name: str            # 'beforeEach', 'afterEach', ...
    body_start: int
    body_end: int
    end_line: int


# ---------------------------------------------------------------------------
# Reading one call
# ---------------------------------------------------------------------------

def read_call(tokens: List[Token], i: int) -> Optional[Tuple[List[str], int]]:
    """For 'test.a.b(' starting at tokens[i], return (['a', 'b'], index of '(')."""
    token = tokens[i]
    if token.type != "Identifier" or token.value != TEST_NAME:
        return None
    if i > 0 and tokens[i - 1].value in (".", "function"):
        return None                                    # /x/.test(s), function test()
    names: List[str] = []
    j = i + 1
    while j + 1 < len(tokens) and tokens[j].value == "." and tokens[j + 1].type == "Identifier":
        names.append(tokens[j + 1].value)
        j += 2
    if j < len(tokens) and tokens[j].value == "(":
        return names, j
    return None


def function_body(tokens: List[Token], first: int, last: int) -> Optional[Tuple[int, int]]:
    """If tokens[first:last] is a function, return the token range of its body."""
    k = first
    if tokens[k].value == "async" and k + 1 < last:
        k += 1
    if tokens[k].value == "function":                  # function (...) { ... }
        while k < last and tokens[k].value != "(":
            k += 1
        if k >= last:
            return None
        body = find_closing(tokens, k) + 1
    else:                                              # (...) => { ... }   or   x => { ... }
        if tokens[k].value == "(":
            k = find_closing(tokens, k) + 1
        elif tokens[k].type == "Identifier":
            k += 1
        else:
            return None
        if k >= last or tokens[k].value != "=>":
            return None
        body = k + 1
    if body >= last:
        return None
    if tokens[body].value == "{":
        return body, find_closing(tokens, body)
    return body, last - 1                              # expression body: x => foo(x)


def first_function(tokens: List[Token], args: List[Tuple[int, int]]) -> Optional[Tuple[int, int]]:
    """Body range of the first argument that is a function, or None."""
    for first, last in args:
        body = function_body(tokens, first, last)
        if body is not None:
            return body
    return None


def read_title(tokens: List[Token], code: str, first: int, last: int) -> str:
    """A plain string gives its value; anything else is kept as written."""
    if last - first == 1 and tokens[first].type == "String":
        return unquote(tokens[first].value)
    return code[tokens[first].start:tokens[last - 1].end]


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------

def body_range(tokens: List[Token], block) -> Tuple[int, int]:
    """Half-open token range (start, end) of the code inside a test or hook body.

    Block body  async () => { a; b }   -> the tokens between '{' and '}'
    Expression  async () => foo(x)     -> every token of foo(x)
    """
    if tokens[block.body_start].value == "{":
        return block.body_start + 1, block.body_end
    return block.body_start, block.body_end + 1


def body_tokens(tokens: List[Token], block) -> List[Token]:
    """The tokens inside a test or hook body (empty list for an empty block)."""
    start, end = body_range(tokens, block)
    return tokens[start:end]


def extract_code(code: str, file_path: str = "<memory>") -> Tuple[List[Token], List[TestBlock], List[HookBlock]]:
    """Return the tokens, test blocks and hook blocks of JavaScript source text."""
    tokens = tokenize(code)
    tests: List[TestBlock] = []
    hooks: List[HookBlock] = []

    for i, token in enumerate(tokens):
        call = read_call(tokens, i)
        if call is None:
            continue
        names, open_index = call
        close_index = find_closing(tokens, open_index)
        args = split_arguments(tokens, open_index + 1, close_index)

        is_test = ".".join(names) in TEST_CHAINS
        is_hook = len(names) == 1 and names[0] in HOOK_NAMES

        if is_test and len(args) >= 2:
            body = first_function(tokens, args[1:])   # title first, then the function
            if body is None:
                continue                               # test.skip(cond, 'reason')
            tests.append(TestBlock(
                file=file_path, line=token.line, column=token.column,
                title=read_title(tokens, code, *args[0]),
                kind=".".join([TEST_NAME] + names),
                skipped=bool(names) and names[0] in SKIP_MODIFIERS,
                body_start=body[0], body_end=body[1],
                end_line=last_line(tokens[body[1]]),
            ))
        elif is_hook:
            body = first_function(tokens, args)        # an optional title may come first
            if body is None:
                continue
            hooks.append(HookBlock(
                file=file_path, line=token.line, column=token.column,
                name=names[0], body_start=body[0], body_end=body[1],
                end_line=last_line(tokens[body[1]]),
            ))

    return tokens, tests, hooks


def extract_file(file_path: str) -> Tuple[List[Token], List[TestBlock], List[HookBlock]]:
    """Extract test and hook blocks from one .js file."""
    code = Path(file_path).read_text(encoding="utf-8-sig")
    return extract_code(code, file_path)


def extract_path(path: str) -> Tuple[List[TestBlock], List[HookBlock]]:
    """Extract from a file, or from every .js file under a directory."""
    target = Path(path)
    files = [target] if target.is_file() else sorted(target.rglob("*.js"))
    tests: List[TestBlock] = []
    hooks: List[HookBlock] = []
    for file in files:
        _, found_tests, found_hooks = extract_file(str(file))
        tests.extend(found_tests)
        hooks.extend(found_hooks)
    return tests, hooks


# ---------------------------------------------------------------------------
# Debug listing: python src/block_extractor.py <file-or-folder>
# ---------------------------------------------------------------------------

def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python src/block_extractor.py <file-or-folder>")
    if not Path(sys.argv[1]).exists():
        sys.exit(f"Path not found: {sys.argv[1]}")
    tests, hooks = extract_path(sys.argv[1])
    for t in tests:
        flag = "  [skipped]" if t.skipped else ""
        print(f"{Path(t.file).name}:{t.line}-{t.end_line}  {t.kind}  {t.title}{flag}")
    for h in hooks:
        print(f"{Path(h.file).name}:{h.line}-{h.end_line}  hook {h.name}")
    print(f"\nTests found: {len(tests)}   Hooks found: {len(hooks)}")


if __name__ == "__main__":
    main()