"""Find every locator in a Playwright test file.

The extractor reads the token list from tokenizer.py and produces one
LocatorOccurrence per locator "row", following the counting rules of the
Fragile Locator definition. It does not judge whether a locator is fragile;
that is the job of the rules that run later.

Resolution policy (no data-flow analysis):
  * string constants are resolved:        const SEL = '#save'
  * locator variables are remembered:     const rows = page.locator('tr')
  * template literals are kept as written
  * concatenations and parameters stay unresolved
"""

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from tokenizer import Token, tokenize


# ---------------------------------------------------------------------------
# What the extractor recognises
# ---------------------------------------------------------------------------

ROOT_NAMES = {"page"}   # objects a chain can start from (add "this.page"-style names here)

# Methods that add a selector to a chain.
SELECTOR_METHODS = {
    "locator", "frameLocator", "getByRole", "getByText", "getByLabel",
    "getByPlaceholder", "getByAltText", "getByTitle", "getByTestId",
}
POSITIONAL_METHODS = {"first", "last", "nth"}
REFINING_METHODS = {"filter", "and", "or"}
CHAIN_METHODS = SELECTOR_METHODS | POSITIONAL_METHODS | REFINING_METHODS

# Methods that only locators have. An unknown identifier followed by one of
# these is treated as a locator variable (filter/and/or are left out because
# arrays have them too).
SELF_IDENTIFYING = SELECTOR_METHODS | POSITIONAL_METHODS

# page.<action>(selector, ...): the selector is the first argument.
PAGE_ACTIONS = {
    "click", "dblclick", "fill", "type", "press", "hover", "check", "uncheck",
    "selectOption", "focus", "tap", "textContent", "innerText", "innerHTML",
    "getAttribute", "inputValue", "isVisible", "isHidden", "isEnabled",
    "isDisabled", "isChecked", "waitForSelector", "setInputFiles",
    "dispatchEvent", "$", "$$", "$eval", "$$eval",
}
DOCUMENT_METHODS = {"querySelector", "querySelectorAll"}

# Step methods whose first argument is a selector string.
SELECTOR_ARGUMENT_METHODS = {"locator", "frameLocator"} | DOCUMENT_METHODS

DECLARATION_KEYWORDS = {"const", "let", "var"}
OPENERS = {"(", "[", "{"}
CLOSERS = {")", "]", "}"}


# ---------------------------------------------------------------------------
# Result objects
# ---------------------------------------------------------------------------

@dataclass
class LocatorStep:
    """One call in a locator chain."""
    method: str                       # 'locator', 'getByRole', 'filter', 'first', ...
    arg_kind: str = "none"            # literal | regex | template | const | number | locator | unresolved | none
    selector: Optional[str] = None    # string value, regex text, or template as written
    index: Optional[int] = None       # for nth(<number>)
    options: Dict[str, str] = field(default_factory=dict)  # option name -> value text as written
    const_name: Optional[str] = None  # set when the selector came from a string constant


@dataclass
class LocatorOccurrence:
    """One locator row, as counted by the definition."""
    file: str
    line: int                         # line of the first token of the expression
    column: int
    expression: str                   # source text of the expression
    root_kind: str                    # page | locator_var | document | stored_selector
    root_name: str
    entry_api: str                    # first method called on the root
    steps: List[LocatorStep]          # what this expression adds itself
    inherited_steps: List[LocatorStep] = field(default_factory=list)  # from the variable it is built on
    parent_resolved: bool = True      # False if built on a variable whose definition was not seen
    terminal_call: Optional[str] = None   # method that ended the chain (click, count, ...)
    assigned_to: Optional[str] = None     # variable this expression is stored in
    var_usages: List[str] = field(default_factory=list)  # direct calls made on that variable later


@dataclass
class Chain:
    """What walk_chain found after a root."""
    steps: List[LocatorStep]
    entry_api: Optional[str]          # first method called on the root
    terminal_call: Optional[str]      # method that ended the chain (click, count, ...)
    end_offset: int                   # where the expression text ends in the source
    suffix: str = ""                  # text appended to the expression (")" for page actions)


@dataclass
class UnresolvedReference:
    """A selector the extractor could not read (not counted as a row)."""
    file: str
    line: int
    expression: str
    reason: str


@dataclass
class LocatorVariable:
    """Symbol table entry for a locator variable."""
    name: str
    steps: List[LocatorStep]          # everything the variable stands for
    usages: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Reading arguments
# ---------------------------------------------------------------------------

ESCAPE = re.compile(r"\\(u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|\r\n|[\s\S])")
SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}


def _decode_escape(match: re.Match) -> str:
    body = match.group(1)
    if body[0] == "u" and len(body) > 1:
        digits = body[2:-1] if body[1] == "{" else body[1:]
        return chr(int(digits, 16))
    if body[0] == "x" and len(body) == 3:
        return chr(int(body[1:], 16))
    if body in ("\n", "\r\n", "\r"):
        return ""                      # line continuation inside a string
    return SIMPLE_ESCAPES.get(body, body)


def unquote(text: str) -> str:
    """Turn the source text of a JS string ('a\\'b') into its value (a'b)."""
    return ESCAPE.sub(_decode_escape, text[1:-1])


def _adjust_depth(token: Token, depth: int) -> int:
    """Return the bracket depth after this token. Template pieces count too."""
    if token.type == "Punctuator":
        if token.value in OPENERS:
            return depth + 1
        if token.value in CLOSERS:
            return depth - 1
    elif token.type == "Template":
        if token.value.endswith("${"):
            depth += 1
        if token.value.startswith("}"):
            depth -= 1
    return depth


def find_closing(tokens: List[Token], open_index: int) -> int:
    """Index of the bracket that closes the one at open_index, or -1."""
    depth = 0
    for k in range(open_index, len(tokens)):
        depth = _adjust_depth(tokens[k], depth)
        if depth == 0:
            return k
    return -1


def split_arguments(tokens: List[Token], start: int, end: int) -> List[Tuple[int, int]]:
    """Split tokens[start:end] on top-level commas. Returns (first, last+1) pairs."""
    parts: List[Tuple[int, int]] = []
    depth = 0
    first = start
    for k in range(start, end):
        token = tokens[k]
        if depth == 0 and token.type == "Punctuator" and token.value == ",":
            parts.append((first, k))
            first = k + 1
        else:
            depth = _adjust_depth(token, depth)
    if first < end:
        parts.append((first, end))
    return parts


def template_end(tokens: List[Token], first: int) -> int:
    """Index of the last piece of the template literal that starts at 'first'."""
    depth = 0
    for k in range(first, len(tokens)):
        value = tokens[k].value
        if tokens[k].type != "Template":
            continue
        if value.endswith("${"):
            depth += 1
        if value.startswith("}"):
            depth -= 1
        if depth == 0:
            return k
    return -1


def parse_options(tokens: List[Token], code: str, first: int, last: int) -> Dict[str, str]:
    """Read { name: value, ... } into {name: value text as written}."""
    if tokens[first].value != "{" or tokens[last - 1].value != "}":
        return {}
    options: Dict[str, str] = {}
    for a, b in split_arguments(tokens, first + 1, last - 1):
        key = tokens[a]
        key_name = unquote(key.value) if key.type == "String" else key.value
        if b - a == 1:                                   # shorthand { name }
            options[key_name] = key.value
        elif b - a >= 3 and tokens[a + 1].value == ":":
            options[key_name] = code[tokens[a + 2].start:tokens[b - 1].end]
    return options


def describe_argument(step: LocatorStep, tokens: List[Token], first: int, last: int,
                      consts: Dict[str, LocatorOccurrence]) -> None:
    """Fill arg_kind / selector / index of a step from its first argument."""
    token = tokens[first]
    count = last - first

    if count == 1 and token.type == "String":
        step.arg_kind, step.selector = "literal", unquote(token.value)
    elif count == 1 and token.type == "RegularExpression":
        step.arg_kind, step.selector = "regex", token.value
    elif count == 1 and token.type == "Template":              # template without ${}
        step.arg_kind, step.selector = "literal", token.value[1:-1]
    elif count == 1 and token.type == "Numeric":
        step.arg_kind = "number"
        step.index = _to_int(token.value)
    elif count == 2 and token.value == "-" and tokens[first + 1].type == "Numeric":
        step.arg_kind = "number"
        value = _to_int(tokens[first + 1].value)
        step.index = -value if value is not None else None
    elif count == 1 and token.type == "Identifier" and token.value in consts:
        step.arg_kind = "const"
        step.const_name = token.value
        step.selector = consts[token.value].steps[0].selector
    elif token.type == "Template" and template_end(tokens, first) == last - 1:
        # `...${x}...` : keep exactly as written
        step.arg_kind = "template"
        step.selector = None  # filled by caller with the source text
    else:
        step.arg_kind = "unresolved"


def _to_int(text: str) -> Optional[int]:
    try:
        return int(text.replace("_", ""), 0)
    except ValueError:
        return None


def make_step(tokens: List[Token], code: str, method: str, open_index: int,
              close_index: int, consts: Dict[str, LocatorOccurrence]) -> LocatorStep:
    """Build a LocatorStep from the call whose '(' is at open_index."""
    step = LocatorStep(method=method)
    args = split_arguments(tokens, open_index + 1, close_index)

    if method == "filter":
        if args:
            step.options = parse_options(tokens, code, *args[0])
    elif method in ("and", "or"):
        step.arg_kind = "locator"
    elif method == "first" or method == "last":
        pass
    elif args:
        describe_argument(step, tokens, *args[0], consts)
        if step.arg_kind == "template":
            step.selector = code[tokens[args[0][0]].start:tokens[args[0][1] - 1].end]
        if len(args) > 1:
            step.options = parse_options(tokens, code, *args[1])
    return step


# ---------------------------------------------------------------------------
# Chains and rows
# ---------------------------------------------------------------------------

def find_root(tokens: List[Token], i: int, variables: Dict[str, LocatorVariable]) -> Optional[str]:
    """Return the kind of root that starts at tokens[i], or None."""
    token = tokens[i]
    if token.type != "Identifier" or i + 3 >= len(tokens):
        return None
    if i > 0 and tokens[i - 1].value == ".":
        return None                                    # foo.page.locator(...) is not ours
    if tokens[i + 1].value != "." or tokens[i + 2].type != "Identifier" or tokens[i + 3].value != "(":
        return None

    method = tokens[i + 2].value
    if token.value in ROOT_NAMES:
        return "page"
    if token.value == "document" and method in DOCUMENT_METHODS:
        return "document"
    if token.value in variables:
        return "locator_var"
    if method in SELF_IDENTIFYING:
        return "locator_var"                           # variable defined where we cannot see it
    return None


def walk_chain(tokens: List[Token], code: str, root_index: int, root_kind: str,
               consts: Dict[str, LocatorOccurrence]) -> Chain:
    """Follow .method(...) calls from the root and collect the steps."""
    steps: List[LocatorStep] = []
    ends: List[int] = []                               # source offset where each step ends
    entry_api: Optional[str] = None
    terminal_call: Optional[str] = None
    suffix = ""
    j = root_index + 1

    while j + 1 < len(tokens) and tokens[j].value == "." and tokens[j + 1].type == "Identifier":
        name = tokens[j + 1].value
        entry_api = entry_api or name
        is_call = j + 2 < len(tokens) and tokens[j + 2].value == "("
        is_action = root_kind == "page" and not steps and name in PAGE_ACTIONS
        if root_kind == "document":
            recognised = name in DOCUMENT_METHODS
        else:
            recognised = name in CHAIN_METHODS or is_action
        close = find_closing(tokens, j + 2) if is_call and recognised else -1
        if close == -1:
            terminal_call = name                       # click(), count(), .length, ...
            break

        steps.append(make_step(tokens, code, "locator" if is_action else name, j + 2, close, consts))
        if is_action:
            # page.click(selector, ...): the locator is the first argument; cut there.
            arguments = split_arguments(tokens, j + 3, close)
            ends.append(tokens[arguments[0][1] - 1].end if arguments else tokens[close].end)
            suffix = ")" if arguments else ""
            break
        ends.append(tokens[close].end)
        if root_kind == "document":
            break
        j = close + 1

    # An and()/or() at the end belongs to a second locator, which is its own row.
    kept = len(steps)
    while kept > 0 and steps[kept - 1].method in ("and", "or"):
        kept -= 1
    end_offset = ends[kept - 1] if kept > 0 else tokens[root_index].end
    return Chain(steps, entry_api, terminal_call, end_offset, suffix)


def contributes(step: LocatorStep) -> bool:
    """Does this step add something written literally at this place?"""
    if step.method.startswith("getBy"):
        return True
    if step.method in SELECTOR_ARGUMENT_METHODS:
        return step.arg_kind in ("literal", "template")
    if step.method in ("first", "last"):
        return True
    if step.method == "nth":
        return step.arg_kind == "number"
    return False


def assigned_name(tokens: List[Token], i: int) -> Optional[str]:
    """Name of the variable in 'NAME = [await] <root>', or None."""
    k = i - 1
    if k >= 0 and tokens[k].value == "await":
        k -= 1
    if k >= 1 and tokens[k].value == "=" and tokens[k - 1].type == "Identifier":
        if k >= 2 and tokens[k - 2].value == ".":
            return None                                # this.name = ...
        return tokens[k - 1].value
    return None


def register_string_constant(tokens: List[Token], code: str, i: int, file_path: str,
                             consts: Dict[str, LocatorOccurrence]) -> None:
    """Remember 'const NAME = "text"'. It becomes a row only if used as a selector."""
    if i + 3 >= len(tokens):
        return
    name, equals, value = tokens[i + 1], tokens[i + 2], tokens[i + 3]
    if name.type != "Identifier" or equals.value != "=":
        return
    is_string = value.type == "String"
    is_plain_template = (value.type == "Template" and value.value.startswith("`")
                         and value.value.endswith("`"))
    if not (is_string or is_plain_template):
        return

    after = tokens[i + 4] if i + 4 < len(tokens) else None
    ends_here = (
        after is None
        or after.value in (";", ",")
        or (after.line > value.line and (after.type in ("Keyword", "Identifier") or after.value == "}"))
    )
    if not ends_here:
        return                                         # e.g. 'a' + b

    text = unquote(value.value) if is_string else value.value[1:-1]
    consts[name.value] = LocatorOccurrence(
        file=file_path, line=tokens[i].line, column=tokens[i].column,
        expression=code[tokens[i].start:value.end],
        root_kind="stored_selector", root_name=name.value, entry_api="const",
        steps=[LocatorStep(method="locator", arg_kind="literal", selector=text)],
    )


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------

def extract_code(code: str, file_path: str = "<memory>") -> Tuple[List[LocatorOccurrence], List[UnresolvedReference]]:
    """Extract all locator rows from JavaScript source text."""
    tokens = tokenize(code)
    consts: Dict[str, LocatorOccurrence] = {}          # string constants seen so far
    variables: Dict[str, LocatorVariable] = {}         # locator variables seen so far
    used_consts: Dict[Tuple[int, int], LocatorOccurrence] = {}
    occurrences: List[LocatorOccurrence] = []
    unresolved: List[UnresolvedReference] = []

    for i, token in enumerate(tokens):
        if token.value in DECLARATION_KEYWORDS and token.type in ("Keyword", "Identifier"):
            register_string_constant(tokens, code, i, file_path, consts)
            continue

        root_kind = find_root(tokens, i, variables)
        if root_kind is None:
            continue

        chain = walk_chain(tokens, code, i, root_kind, consts)
        steps, entry_api, terminal_call = chain.steps, chain.entry_api, chain.terminal_call
        expression = code[token.start:chain.end_offset] + chain.suffix
        variable = variables.get(token.value) if root_kind == "locator_var" else None

        # A string constant used as a selector is logged once, at its definition.
        for step in steps:
            if step.arg_kind == "const" and step.method in SELECTOR_ARGUMENT_METHODS:
                stored = consts[step.const_name]
                used_consts[(stored.line, stored.column)] = stored

        # Calls made directly on a variable (rows.count()) tell us how it is used.
        if variable is not None and not steps and entry_api:
            variable.usages.append(entry_api)

        name = assigned_name(tokens, i)
        inherited = list(variable.steps) if variable else []
        occurrence = None
        if any(contributes(step) for step in steps):
            occurrence = LocatorOccurrence(
                file=file_path, line=token.line, column=token.column,
                expression=expression, root_kind=root_kind, root_name=token.value,
                entry_api=entry_api or "", steps=steps,
                inherited_steps=inherited,
                parent_resolved=(root_kind != "locator_var" or variable is not None),
                terminal_call=terminal_call, assigned_to=name,
            )
            occurrences.append(occurrence)
        else:
            for step in steps:
                if step.method in SELECTOR_ARGUMENT_METHODS and step.arg_kind == "unresolved":
                    unresolved.append(UnresolvedReference(
                        file_path, token.line, expression, f"{step.method}() argument is not a literal"))
                    break

        # Remember locator variables so later chains can build on them.
        if name and terminal_call is None and entry_api in CHAIN_METHODS and root_kind != "document":
            variables[name] = LocatorVariable(name=name, steps=inherited + steps)
            if occurrence is not None:
                occurrence.var_usages = variables[name].usages

    occurrences.extend(used_consts.values())
    occurrences.sort(key=lambda o: (o.line, o.column))
    return occurrences, unresolved


def extract_file(file_path: str) -> Tuple[List[LocatorOccurrence], List[UnresolvedReference]]:
    """Extract all locator rows from one .js file."""
    code = Path(file_path).read_text(encoding="utf-8-sig")
    return extract_code(code, file_path)


def extract_path(path: str) -> Tuple[List[LocatorOccurrence], List[UnresolvedReference]]:
    """Extract from a file, or from every .js file under a directory."""
    target = Path(path)
    files = [target] if target.is_file() else sorted(target.rglob("*.js"))
    occurrences: List[LocatorOccurrence] = []
    unresolved: List[UnresolvedReference] = []
    for file in files:
        found, missed = extract_file(str(file))
        occurrences.extend(found)
        unresolved.extend(missed)
    return occurrences, unresolved


# ---------------------------------------------------------------------------
# Debug listing: python src/locator_extractor.py <file-or-folder>
# ---------------------------------------------------------------------------

def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python src/locator_extractor.py <file-or-folder>")
    occurrences, unresolved = extract_path(sys.argv[1])
    for o in occurrences:
        text = " ".join(o.expression.split())
        print(f"{Path(o.file).name}:{o.line}  [{o.root_kind}/{o.entry_api}]  {text}")
    print(f"\nLocators found: {len(occurrences)}")
    if unresolved:
        print(f"\nUnresolved references ({len(unresolved)}):")
        for u in unresolved:
            print(f"  {Path(u.file).name}:{u.line}  {' '.join(u.expression.split())}  ({u.reason})")


if __name__ == "__main__":
    main()
