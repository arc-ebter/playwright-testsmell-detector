"""Read a Playwright selector string into parts and steps.

A selector such as   xpath=/html/body >> css=div > a:nth-child(2)
is split into PARTS at '>>' (the same way Playwright does it). Each part has
an engine (css, xpath, text, ...). CSS and XPath parts are turned into the
same list of STEPS, so the Fragile Locator rules do not need to care which
syntax was used.

A step describes one element in a chain:
    relation   how it is reached from the previous step (child, descendant, ...)
    tag        element name or '*'
    conditions attribute tests: #id, .class, [attr=value], @attr='value'
    pseudos    CSS pseudo-classes: :nth-child(3), :has-text("x")
    indexes    XPath positions: [2], [last()]
    predicates the XPath predicates that are not plain positions, as written
    text_tests XPath predicates that compare text

Nothing here decides whether a selector is fragile.
"""

import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from typing import List, Optional, Tuple

from locator_extractor import DOCUMENT_METHODS, SELECTOR_ARGUMENT_METHODS, LocatorStep

# Stands for a ${...} substitution of a template literal. It counts as an
# ordinary name character, so  `tool-${name}`  parses as the class "tool-<DYNAMIC>".
DYNAMIC = "\uE000"


# ---------------------------------------------------------------------------
# Result objects
# ---------------------------------------------------------------------------

@dataclass
class Condition:
    """One attribute test, written in CSS or in an XPath predicate."""
    name: str      # 'id', 'class', 'data-testid', 'style', 'name()', ...
    op: str        # '=' '~=' (word in list) '*=' (contains) '^=' '$=' '|=' or 'exists'
    value: str


@dataclass
class Pseudo:
    name: str                  # 'nth-child', 'has-text', 'first-child', ...
    argument: Optional[str]    # text between the brackets, as written


@dataclass
class Step:
    relation: str = "descendant"   # descendant | child | next_sibling | later_sibling |
                                   # earlier_sibling | parent | ancestor | self | following | preceding
    first_in_chain: bool = True    # first step of a chain (or of a comma/union alternative)
    tag: Optional[str] = None
    conditions: List[Condition] = field(default_factory=list)
    pseudos: List[Pseudo] = field(default_factory=list)
    indexes: List[str] = field(default_factory=list)
    predicates: List[str] = field(default_factory=list)
    text_tests: List[str] = field(default_factory=list)

    def id_values(self) -> List[str]:
        return [c.value for c in self.conditions if c.name == "id"]

    def class_tokens(self) -> List[str]:
        """Class names mentioned. An exact @class='a b' gives ['a', 'b']."""
        tokens: List[str] = []
        for c in self.conditions:
            if c.name == "class" and c.op != "exists":
                tokens.extend(c.value.split() if c.op == "=" else [c.value])
        return tokens


@dataclass
class SelectorPart:
    engine: str                    # css | xpath | text | role | id | testid | nth | <other name>
    body: str                      # text after the 'engine=' prefix
    steps: List[Step] = field(default_factory=list)
    absolute: bool = False         # XPath starting with a single '/'
    result_index: Optional[str] = None   # XPath (//a)[1]: position in the whole result set
    ok: bool = True                # False if the body could not be read


@dataclass
class ParsedSelector:
    raw: str
    parts: List[SelectorPart]
    dynamic: bool = False          # contains a ${...} substitution

    @property
    def ok(self) -> bool:
        return all(part.ok for part in self.parts)


# ---------------------------------------------------------------------------
# Splitting into parts (follows Playwright's selector parser)
# ---------------------------------------------------------------------------

ENGINE_NAME = re.compile(r"^[a-zA-Z_0-9\-+:*]+$")
TESTID_ENGINES = {"data-testid", "data-test-id", "data-test"}


def mask_substitutions(text: str) -> Tuple[str, bool]:
    """Replace every ${...} by the DYNAMIC character."""
    out: List[str] = []
    found = False
    i = 0
    while i < len(text):
        if text.startswith("${", i):
            depth, j = 1, i + 2
            while j < len(text) and depth:
                depth += {"{": 1, "}": -1}.get(text[j], 0)
                j += 1
            out.append(DYNAMIC)
            found = True
            i = j
        else:
            out.append(text[i])
            i += 1
    return "".join(out), found


def split_parts(text: str) -> List[str]:
    """Split on '>>' that is outside quotes."""
    parts: List[str] = []
    quote: Optional[str] = None
    start = 0
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text):
            i += 2
            continue
        if c == quote:
            quote = None
        elif quote is None and c in "\"'`":
            quote = c
        elif quote is None and text.startswith(">>", i):
            parts.append(text[start:i])
            i += 2
            start = i
            continue
        i += 1
    parts.append(text[start:])
    return parts


def split_engine(part_text: str) -> Tuple[str, str]:
    """Return (engine, body) for one part, using Playwright's detection rules."""
    part = part_text.strip()
    eq = part.find("=")
    if eq != -1 and ENGINE_NAME.match(part[:eq].strip()):
        name = part[:eq].strip().lstrip("*").lower()
        if name in ("css", "css:light"):
            name = "css"
        elif name in TESTID_ENGINES:
            name = "testid"
        return name, part[eq + 1:]
    if len(part) > 1 and part[0] == part[-1] and part[0] in "\"'":
        return "text", part
    if re.match(r"^\(*//", part) or part.startswith(".."):
        return "xpath", part
    return "css", part


# ---------------------------------------------------------------------------
# Small helpers shared by the CSS and XPath readers
# ---------------------------------------------------------------------------

IDENT_CHAR = re.compile(r"[A-Za-z0-9_\-\u0080-\uFFFF]")
HEX_ESCAPE = re.compile(r"\\([0-9a-fA-F]{1,6})[ \t\n\r\f]?")


def skip_spaces(text: str, i: int) -> int:
    while i < len(text) and text[i].isspace():
        i += 1
    return i


def read_ident(text: str, i: int) -> Tuple[str, int]:
    """Read a CSS name, decoding escapes:  \\31  ->  '1'."""
    out: List[str] = []
    while i < len(text):
        c = text[i]
        if c == "\\":
            match = HEX_ESCAPE.match(text, i)
            if match:
                code = int(match.group(1), 16)
                out.append(chr(code) if 0 < code <= 0x10FFFF else "\ufffd")
                i = match.end()
                continue
            if i + 1 < len(text):
                out.append(text[i + 1])
                i += 2
                continue
            break
        if IDENT_CHAR.match(c):
            out.append(c)
            i += 1
            continue
        break
    return "".join(out), i


def read_group(text: str, i: int) -> Optional[Tuple[str, int]]:
    """text[i] is '(' or '['. Return (inside, index after the closing bracket)."""
    open_char = text[i]
    close_char = ")" if open_char == "(" else "]"
    depth = 0
    quote: Optional[str] = None
    j = i
    while j < len(text):
        c = text[j]
        if c == "\\":
            j += 2
            continue
        if quote:
            if c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == open_char:
            depth += 1
        elif c == close_char:
            depth -= 1
            if depth == 0:
                return text[i + 1:j], j + 1
        j += 1
    return None


# ---------------------------------------------------------------------------
# CSS
# ---------------------------------------------------------------------------

CSS_COMBINATORS = {">": "child", "+": "next_sibling", "~": "later_sibling"}
ATTRIBUTE = re.compile(
    r"""^\s*([^\s~|^$*=\]]+)\s*(?:([~|^$*]?=)\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[^\s\]]+)\s*[iIsS]?)?\s*$"""
)


def parse_attribute(inside: str) -> Optional[Condition]:
    """Read the text inside [...]:  data-id="x"  ->  Condition('data-id', '=', 'x')."""
    match = ATTRIBUTE.match(inside)
    if not match:
        return None
    name, op, value = match.group(1), match.group(2), match.group(3)
    if op is None:
        return Condition(name, "exists", "")
    if value[0] in "\"'":
        value = value[1:-1]
    return Condition(name, op, re.sub(r"\\(.)", r"\1", value))


def parse_compound(text: str, i: int) -> Tuple[Optional[Step], int]:
    """Read  tag#id.class[attr]:pseudo  starting at i. Returns (None, i) if nothing is there."""
    step = Step()
    start = i
    if i < len(text) and text[i] == "*":
        step.tag = "*"
        i += 1
    else:
        name, i = read_ident(text, i)
        if name:
            step.tag = name.lower()

    while i < len(text):
        c = text[i]
        if c in "#.":
            name, j = read_ident(text, i + 1)
            if not name:
                return None, i
            step.conditions.append(Condition("id", "=", name) if c == "#" else Condition("class", "~=", name))
            i = j
        elif c == "[":
            group = read_group(text, i)
            condition = parse_attribute(group[0]) if group else None
            if condition is None:
                return None, i
            step.conditions.append(condition)
            i = group[1]
        elif c == ":":
            j = i + 2 if text.startswith("::", i) else i + 1
            name, j = read_ident(text, j)
            if not name:
                return None, i
            argument = None
            if j < len(text) and text[j] == "(":
                group = read_group(text, j)
                if group is None:
                    return None, i
                argument, j = group[0].strip(), group[1]
            step.pseudos.append(Pseudo(name.lower(), argument))
            i = j
        else:
            break

    return (step, i) if i > start else (None, i)


def parse_css(text: str) -> Optional[List[Step]]:
    """Read a CSS selector (or comma list) into steps. None if it cannot be read."""
    steps: List[Step] = []
    i = skip_spaces(text, 0)
    relation = "descendant"
    first = True
    while i < len(text):
        c = text[i]
        if c == ",":
            first, relation = True, "descendant"
            i = skip_spaces(text, i + 1)
        elif c in CSS_COMBINATORS:
            relation = CSS_COMBINATORS[c]
            i = skip_spaces(text, i + 1)
        else:
            step, j = parse_compound(text, i)
            if step is None:
                return None
            step.relation, step.first_in_chain = relation, first
            steps.append(step)
            first, relation = False, "descendant"
            i = skip_spaces(text, j)
    return steps if steps else None


# ---------------------------------------------------------------------------
# XPath
# ---------------------------------------------------------------------------

AXIS_RELATIONS = {
    "child": "child", "descendant": "descendant", "descendant-or-self": "descendant",
    "parent": "parent", "ancestor": "ancestor", "ancestor-or-self": "ancestor",
    "following-sibling": "later_sibling", "preceding-sibling": "earlier_sibling",
    "following": "following", "preceding": "preceding", "self": "self", "attribute": "child",
}
AXIS = re.compile(r"([a-z][a-z\-]*)::")
XPATH_NAME = re.compile(r"[A-Za-z_][\w\-.:]*")

QUOTED = r"""(?:"([^"]*)"|'([^']*)')"""
INDEX_PREDICATE = re.compile(
    r"^(?:\d+|last\(\)(?:\s*-\s*\d+)?|position\(\)\s*(?:=|!=|<=|>=|<|>)\s*(?:\d+|last\(\)))$"
)
EQUALS_TEST = re.compile(r"(?<![!<>])@([\w:\-]+)\s*\)?\s*=\s*" + QUOTED)
CONTAINS_TEST = re.compile(r"contains\(\s*(?:normalize-space\(\s*)?@([\w:\-]+)\s*\)?\s*,\s*" + QUOTED + r"\s*\)")
STARTS_TEST = re.compile(r"starts-with\(\s*@([\w:\-]+)\s*,\s*" + QUOTED + r"\s*\)")
ENDS_TEST = re.compile(r"ends-with\(\s*@([\w:\-]+)\s*,\s*" + QUOTED + r"\s*\)")
NAME_TEST = re.compile(r"\bname\(\)\s*=\s*" + QUOTED)
ATTRIBUTE_MENTION = re.compile(r"@([\w:\-]+)")
TEXT_TEST = re.compile(r"\btext\(\)|normalize-space\(\s*(?:\.|text\(\))?\s*\)|contains\(\s*\.\s*,|(?<![\w@\]\)])\.\s*=")


def conditions_from_predicate(predicate: str) -> List[Condition]:
    """Find the attribute tests inside an XPath predicate (and/or/not are ignored)."""
    found: List[Condition] = []
    for regex, op in ((EQUALS_TEST, "="), (CONTAINS_TEST, "*="), (STARTS_TEST, "^="), (ENDS_TEST, "$=")):
        for m in regex.finditer(predicate):
            found.append(Condition(m.group(1), op, m.group(2) if m.group(2) is not None else m.group(3)))
    for m in NAME_TEST.finditer(predicate):
        found.append(Condition("name()", "=", m.group(1) if m.group(1) is not None else m.group(2)))
    # attributes only mentioned, e.g. [@disabled]
    without_strings = re.sub(QUOTED, "''", predicate)
    named = {c.name for c in found}
    for m in ATTRIBUTE_MENTION.finditer(without_strings):
        if m.group(1) not in named:
            found.append(Condition(m.group(1), "exists", ""))
            named.add(m.group(1))
    return found


def add_predicate(step: Step, predicate: str) -> None:
    predicate = predicate.strip()
    if INDEX_PREDICATE.match(predicate):
        step.indexes.append(re.sub(r"\s+", "", predicate))
        return
    step.predicates.append(predicate)
    step.conditions.extend(conditions_from_predicate(predicate))
    if TEXT_TEST.search(predicate):
        step.text_tests.append(predicate)


def read_predicates(text: str, i: int) -> Optional[Tuple[List[str], int]]:
    """Read consecutive [...] after a step."""
    predicates: List[str] = []
    while i < len(text) and text[i] == "[":
        group = read_group(text, i)
        if group is None:
            return None
        predicates.append(group[0])
        i = group[1]
    return predicates, i


def parse_xpath(text: str) -> Optional[Tuple[List[Step], bool, Optional[str]]]:
    """Read an XPath location path. Returns (steps, absolute, result_index) or None."""
    steps: List[Step] = []
    absolute = False
    result_index: Optional[str] = None
    separator: Optional[str] = None
    first = True
    i = skip_spaces(text, 0)

    while i < len(text):
        c = text[i]
        if c == "|":                                    # union: a new alternative
            first, separator = True, None
            i = skip_spaces(text, i + 1)
        elif text.startswith("//", i):
            separator = "//"
            i = skip_spaces(text, i + 2)
        elif c == "/":
            separator = "/"
            i = skip_spaces(text, i + 1)
        elif c == "(":                                  # (path)[n]
            group = read_group(text, i)
            inner = parse_xpath(group[0]) if group else None
            if inner is None:
                return None
            steps.extend(inner[0])
            absolute = absolute or inner[1]
            read = read_predicates(text, group[1])
            if read is None:
                return None
            for predicate in read[0]:
                if INDEX_PREDICATE.match(predicate.strip()):
                    result_index = re.sub(r"\s+", "", predicate)
                elif steps:
                    add_predicate(steps[-1], predicate)
            first, separator = False, None
            i = skip_spaces(text, read[1])
        else:
            step = Step()
            axis = AXIS.match(text, i)
            if axis:
                i = axis.end()
            if i >= len(text):
                return None                                 # e.g. 'ancestor::' with nothing after it
            if text.startswith("..", i):
                step.tag, i = "..", i + 2
            elif text[i] == ".":
                step.tag, i = ".", i + 1
            elif text.startswith("@*", i):
                step.tag, i = "@*", i + 2
            elif text[i] == "@":
                name = XPATH_NAME.match(text, i + 1)
                if name is None:
                    return None
                step.tag, i = "@" + name.group(), name.end()
            elif text[i] == "*":
                step.tag, i = "*", i + 1
            else:
                name = XPATH_NAME.match(text, i)
                if name is None:
                    return None
                step.tag, i = name.group().lower(), name.end()   # HTML names ignore case
                if i < len(text) and text[i] == "(":            # node tests: text(), node()
                    group = read_group(text, i)
                    if group is None:
                        return None
                    step.tag, i = step.tag + "()", group[1]

            read = read_predicates(text, i)
            if read is None:
                return None
            for predicate in read[0]:
                add_predicate(step, predicate)
            i = skip_spaces(text, read[1])

            if axis:
                step.relation = AXIS_RELATIONS.get(axis.group(1), "child")
            elif step.tag == "..":
                step.relation = "parent"
            elif step.tag == ".":
                step.relation = "self"
            else:
                step.relation = "descendant" if separator == "//" else "child"
            step.first_in_chain = first
            if first and separator == "/":
                absolute = True
            steps.append(step)
            first, separator = False, None

    return (steps, absolute, result_index) if steps else None


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------

def parse_part(part_text: str, css_only: bool = False) -> SelectorPart:
    """Read one part (the text between '>>' separators)."""
    engine, body = ("css", part_text) if css_only else split_engine(part_text)
    part = SelectorPart(engine=engine, body=body.strip())

    if engine in ("css", "role"):
        steps = parse_css(body)
        part.ok = steps is not None
        part.steps = steps or []
    elif engine == "xpath":
        result = parse_xpath(body)
        part.ok = result is not None
        if result:
            part.steps, part.absolute, part.result_index = result
    elif engine in ("id", "testid"):
        name = "id" if engine == "id" else "data-testid"
        value = part.body.strip("\"'")
        part.steps = [Step(conditions=[Condition(name, "=", value)])]
    return part


@lru_cache(maxsize=None)
def parse_selector(text: str, css_only: bool = False) -> ParsedSelector:
    """Read a full selector string. css_only is for document.querySelector.

    Results are cached, because several rules read the same selector.
    Treat the returned objects as read-only.
    """
    masked, dynamic = mask_substitutions(text)
    texts = [masked] if css_only else split_parts(masked)
    return ParsedSelector(raw=text, parts=[parse_part(t, css_only) for t in texts], dynamic=dynamic)


def parse_step(step: LocatorStep) -> Optional[ParsedSelector]:
    """Parse the selector string of an extractor step, or None if it has none."""
    if step.method not in SELECTOR_ARGUMENT_METHODS or step.selector is None:
        return None
    if step.arg_kind not in ("literal", "const", "template"):
        return None
    text = step.selector.strip("`") if step.arg_kind == "template" else step.selector
    return parse_selector(text, css_only=step.method in DOCUMENT_METHODS)


# ---------------------------------------------------------------------------
# Debug display: python src/selector_parser.py "<selector>"
# ---------------------------------------------------------------------------

def format_step(step: Step) -> str:
    text = (step.tag or "").replace(DYNAMIC, "${}")
    for c in step.conditions:
        if c.name == "id" and c.op == "=":
            text += "#" + c.value.replace(DYNAMIC, "${}")
        elif c.name == "class" and c.op == "~=":
            text += "." + c.value.replace(DYNAMIC, "${}")
        elif c.op == "exists":
            text += f"[{c.name}]"
        else:
            text += f"[{c.name}{c.op}{c.value.replace(DYNAMIC, '${}')}]"
    for p in step.pseudos:
        text += f":{p.name}" + (f"({p.argument})" if p.argument is not None else "")
    for index in step.indexes:
        text += f"[{index}]"
    if step.text_tests:
        text += "{text}"
    return f"{step.relation}:{text or '(any)'}"


def format_selector(selector: ParsedSelector) -> str:
    shown = []
    for part in selector.parts:
        steps = " | ".join(format_step(s) for s in part.steps)
        extra = (" absolute" if part.absolute else "") + (f" result[{part.result_index}]" if part.result_index else "")
        flag = "" if part.ok else " UNPARSED"
        shown.append(f"{part.engine}{extra}{flag}: {steps or part.body}")
    return "  >>  ".join(shown)


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit('Usage: python src/selector_parser.py "<selector>"')
    selector = parse_selector(sys.argv[1])
    print(format_selector(selector))


if __name__ == "__main__":
    main()
