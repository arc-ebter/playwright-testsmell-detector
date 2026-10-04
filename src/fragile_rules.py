"""Rules that detect the mechanisms of a Fragile Locator.

Implemented scope: F1, F2, F3, F4, F5. The definition describes eight
mechanisms (F1 - F8); F6 (dynamic ID), F7 (presentational class) and
F8 (under-specified locator) are described in the thesis but not implemented.
The full eight-rule version is kept under the git tag fragile-locator-f1-f8.

Every rule is a plain function  detect_fN(row) -> Optional[str]:
it returns a short description of the evidence when the mechanism is
present in the locator row, or None when it is not. A row can have
several mechanisms; choosing the dominant one is done elsewhere.

Which selector a rule judges (see selector_parts):
  * a row that writes a selector is judged by its own selector only;
    the parent's mechanisms belong to the parent's row;
  * a row that only adds a position or filter to a variable (cards.first())
    has no selector of its own and is judged by the variable's selector.
    This is how the catalogue labels such rows (decision 2 and its siblings).
"""

import re
import sys
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from locator_extractor import SELECTOR_ARGUMENT_METHODS, LocatorOccurrence, LocatorStep, extract_path
from selector_parser import SelectorPart, Step, parse_css, parse_step


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

# Elements that exist exactly once in every page (decision 5).
SINGLE_ELEMENT_TAGS = {"html", "body"}


def is_literal_position(step: LocatorStep) -> bool:
    """first(), last() or nth(<number>). nth(i) with a variable is not literal."""
    return step.method in ("first", "last") or (step.method == "nth" and step.arg_kind == "number")


def parts_of(steps: List[LocatorStep]) -> List[SelectorPart]:
    """All selector parts of these steps, in order."""
    parts: List[SelectorPart] = []
    for step in steps:
        selector = parse_step(step)
        if selector is not None:
            parts.extend(selector.parts)
    return parts


def writes_selector(row: LocatorOccurrence) -> bool:
    """Does the row add a selector of its own (not only a position or a filter)?"""
    return any(step.method in SELECTOR_ARGUMENT_METHODS or step.method.startswith("getBy")
               for step in row.steps)


def selector_parts(row: LocatorOccurrence) -> List[SelectorPart]:
    """The selector parts the selector rules judge for this row.

    The row's own parts if it writes a selector; otherwise (cards.first())
    the parts of the variable it is built on.
    """
    return parts_of(row.steps if writes_selector(row) else row.inherited_steps)


def last_part_steps(step: LocatorStep):
    """The selector steps of the last '>>' part of a locator step, or None."""
    selector = parse_step(step)
    if selector is None or not selector.parts:
        return None
    part = selector.parts[-1]
    if not part.ok or part.engine not in ("css", "xpath") or not part.steps:
        return None
    return part.steps


def selects_parent(step: LocatorStep) -> bool:
    """locator('xpath=..') or 'xpath=parent::*': one parent for each element it starts from."""
    steps = last_part_steps(step) if step.method == "locator" else None
    return steps is not None and steps[-1].relation == "parent"


def selects_root_element(step: LocatorStep) -> bool:
    """locator('body') or locator('html')."""
    steps = last_part_steps(step) if step.method == "locator" else None
    return steps is not None and len(steps) == 1 and steps[0].tag in SINGLE_ELEMENT_TAGS


def matches_at_most_one(chain: List[LocatorStep], i: int) -> bool:
    """Can chain[0..i] match at most one element, judging by its steps alone?

    True after a literal position, after html/body, and after a parent step
    that is itself applied to something that matches at most one element.
    """
    if i < 0:
        return False
    step = chain[i]
    if is_literal_position(step) or selects_root_element(step):
        return True
    if selects_parent(step):
        return matches_at_most_one(chain, i - 1)
    return False


# ---------------------------------------------------------------------------
# F4: positional API
# ---------------------------------------------------------------------------

def detect_f4(row: LocatorOccurrence) -> Optional[str]:
    """.first(), .last() or .nth(<number>) written in this row (decision 1).

    A position that narrows a locator which already matches at most one
    element is redundant and not counted:  table.locator('xpath=..').first()
    where table = page.locator('table').first().
    """
    chain = row.inherited_steps + row.steps
    offset = len(row.inherited_steps)
    for position, step in enumerate(row.steps, start=offset):
        if is_literal_position(step) and not matches_at_most_one(chain, position - 1):
            return f".nth({step.index})" if step.method == "nth" else f".{step.method}()"
    return None


# ---------------------------------------------------------------------------
# F3: positional selector
# ---------------------------------------------------------------------------

POSITIONAL_PSEUDOS = {
    "nth-child", "nth-last-child", "nth-of-type", "nth-last-of-type",
    "first-child", "last-child", "first-of-type", "last-of-type", "nth-match",
}
# relation -> how it is written (CSS combinator or XPath axis)
SIBLING_RELATIONS = {"next_sibling": "+", "later_sibling": "~ / following-sibling::",
                     "earlier_sibling": "preceding-sibling::"}
NESTED_SELECTOR_PSEUDOS = {"has", "is", "where", "not"}   # their argument is itself a selector


def position_in_steps(steps: List[Step]) -> Optional[str]:
    """Find a position written into selector steps, including inside :has(...)."""
    for step in steps:
        if step.relation in SIBLING_RELATIONS:
            return f"sibling step {SIBLING_RELATIONS[step.relation]}"
        for pseudo in step.pseudos:
            if pseudo.name in POSITIONAL_PSEUDOS:
                return f":{pseudo.name}" + (f"({pseudo.argument})" if pseudo.argument else "")
            if pseudo.name in NESTED_SELECTOR_PSEUDOS and pseudo.argument:
                inner = parse_css(pseudo.argument)
                found = position_in_steps(inner) if inner else None
                if found:
                    return f"{found} inside :{pseudo.name}()"
    return None


def detect_f3(row: LocatorOccurrence) -> Optional[str]:
    """Position written into the selector string (decision 14).

    :nth-child() and similar pseudo-classes, the sibling combinators + and ~,
    the XPath sibling axes, and Playwright's nth= engine.
    """
    for part in selector_parts(row):
        if part.engine == "nth":
            return f"nth={part.body}"
        found = position_in_steps(part.steps)
        if found:
            return found
    return None


# ---------------------------------------------------------------------------
# F1: absolute or indexed XPath
# ---------------------------------------------------------------------------

# Reverse axes count backwards from the context element, so [1] means "nearest"
# rather than a position (decision 17). Only forward steps can carry an F1 index.
REVERSE_RELATIONS = {"parent", "ancestor", "earlier_sibling", "preceding"}


def detect_f1(row: LocatorOccurrence) -> Optional[str]:
    """XPath that starts at the page root, or picks by numeric position.

    /html/body/div   absolute path
    //div[3]/span    index on a forward step ([2], [last()], [position()=2])
    (//a)[1]         index on the whole result set
    """
    for part in selector_parts(row):
        if part.engine != "xpath":
            continue
        if part.absolute:
            return "absolute XPath (starts at the page root)"
        if part.result_index:
            return f"index on the whole result set: (...)[{part.result_index}]"
        for step in part.steps:
            if step.indexes and step.relation not in REVERSE_RELATIONS:
                return f"index on a step: {step.tag}[{step.indexes[0]}]"
    return None


# ---------------------------------------------------------------------------
# F2: structural chain
# ---------------------------------------------------------------------------

# Elements that carry no meaning of their own: they exist for layout.
GENERIC_TAGS = {"div", "span", "*"}
# Parent > child pairs fixed by HTML itself; they cannot be refactored (decision 10).
INTRINSIC_PAIRS = {
    ("html", "head"), ("html", "body"),
    ("table", "caption"), ("table", "colgroup"), ("table", "thead"), ("table", "tbody"),
    ("table", "tfoot"), ("table", "tr"), ("colgroup", "col"),
    ("thead", "tr"), ("tbody", "tr"), ("tfoot", "tr"), ("tr", "td"), ("tr", "th"),
    ("ul", "li"), ("ol", "li"), ("menu", "li"), ("dl", "dt"), ("dl", "dd"),
    ("select", "option"), ("select", "optgroup"), ("optgroup", "option"), ("datalist", "option"),
}
INTRINSIC_TAGS = {child for _, child in INTRINSIC_PAIRS} - {"head", "body"}


def element_name(step: Step) -> Optional[str]:
    """The element a step selects. XPath *[name()='svg'] selects svg."""
    if step.tag == "*":
        for condition in step.conditions:
            if condition.name == "name()":
                return condition.value.lower()
    return step.tag


def is_identified(step: Step) -> bool:
    """Does the step name the element (id, class, attribute, text), not just its tag or position?"""
    if any(condition.name != "name()" for condition in step.conditions) or step.text_tests:
        return True
    return any(pseudo.name not in POSITIONAL_PSEUDOS for pseudo in step.pseudos)


def is_positioned(step: Step) -> bool:
    return bool(step.indexes) or any(pseudo.name in POSITIONAL_PSEUDOS for pseudo in step.pseudos)


def structural_step(steps: List[Step], nested: bool = False) -> Optional[str]:
    """Find one structural step (decision 19: one is enough).

    nested=True is for the argument of :has(...), where a leading '>' is written structure.
    """
    for i, step in enumerate(steps):
        name = element_name(step)
        previous = None if step.first_in_chain else steps[i - 1]

        # A fixed parent step: xpath=.. or parent:: (ancestor:: is a search, decision 17)
        if step.relation == "parent":
            return "fixed parent step (..)"

        # A child step between elements whose nesting the developer wrote
        if step.relation == "child" and (previous is not None or nested):
            parent_name = element_name(previous) if previous else None
            if (parent_name, name) not in INTRINSIC_PAIRS:
                return f"child step {parent_name or ''} > {name or '(any)'}".replace("  ", " ")

        # A step through an element identified only by its tag or position (//div[2]//input)
        is_last = i + 1 == len(steps) or steps[i + 1].first_in_chain
        if (not is_last and not is_identified(step) and name not in INTRINSIC_TAGS
                and (name in GENERIC_TAGS or is_positioned(step))):
            return f"step through an unnamed {name}"

        # The same inside :has(...), :is(...), :not(...)
        for pseudo in step.pseudos:
            if pseudo.name in NESTED_SELECTOR_PSEUDOS and pseudo.argument:
                inner = parse_css(pseudo.argument)
                found = structural_step(inner, nested=True) if inner else None
                if found:
                    return f"{found} inside :{pseudo.name}()"
    return None


def detect_f2(row: LocatorOccurrence) -> Optional[str]:
    """The selector walks through layout levels: add or remove a wrapper and it breaks.

    Not F2: structure fixed by HTML (tbody > tr, decision 10), descendant search from a
    named anchor (.modal .title, decision 12), and ancestor:: search (decision 17).
    """
    for part in selector_parts(row):
        found = structural_step(part.steps)
        if found:
            return found
    return None


# ---------------------------------------------------------------------------
# F5: generated class
# ---------------------------------------------------------------------------

# Class names produced by build tooling. They change when the app is rebuilt.
# The first three occur in the development corpus; the others come from the
# tools' documentation and were added before the evaluation set was collected.
GENERATED_CLASS_PATTERNS = {
    # styled-components component id: one letters-only segment (sc-fyXIqh, sc-ibashp).
    # Hand-written classes such as sc-block-modal have more segments.
    "styled-components": re.compile(r"^sc-[A-Za-z]{5,7}$"),
    # Emotion: css-<hash>, optionally followed by a label (css-ackcql, css-b62m3t-container)
    "Emotion": re.compile(r"^css-[a-z0-9]{5,8}(?:-[A-Za-z0-9_-]+)?$"),
    # Obfuscated short name mixing digits, capitals and small letters (BYM4Nd)
    "obfuscated": re.compile(r"^(?=.*\d)(?=.*[A-Z])(?=.*[a-z])[A-Za-z0-9]{5,8}$"),
    # CSS Modules: <file>_<local>__<5-character hash> (Button_primary__3xYz1).
    # The hash must contain a digit or a capital, so BEM names (card__title) do not match.
    "CSS Modules": re.compile(r"^[A-Za-z][A-Za-z0-9-]*_{1,2}[A-Za-z0-9-]+_{2,3}(?=[\w-]*[0-9A-Z])[\w-]{5}$"),
    # JSS / MUI v4: counters that change with load order (jss123, makeStyles-root-12)
    "JSS": re.compile(r"^(?:jss\d+|(?:makeStyles|withStyles)-[\w-]+-\d+)$"),
}


def generated_class(token: str) -> Optional[str]:
    """Name of the tool pattern a class token matches, or None."""
    for tool, pattern in GENERATED_CLASS_PATTERNS.items():
        if pattern.match(token):
            return tool
    return None


def detect_f5(row: LocatorOccurrence) -> Optional[str]:
    """A class name generated by build tooling (CSS-in-JS hashing, minification)."""
    for part in selector_parts(row):
        for step in part.steps:
            for token in step.class_tokens():
                tool = generated_class(token)
                if tool:
                    return f"generated class .{token} ({tool})"
    return None


# ---------------------------------------------------------------------------
# Running the rules
# ---------------------------------------------------------------------------

RULES: Dict[str, Callable[[LocatorOccurrence], Optional[str]]] = {
    "F4": detect_f4,
    "F3": detect_f3,
    "F1": detect_f1,
    "F5": detect_f5,
    "F2": detect_f2,
}


def find_mechanisms(row: LocatorOccurrence) -> Dict[str, str]:
    """Run every rule on a row. Returns {mechanism code: evidence}."""
    found: Dict[str, str] = {}
    for code, rule in RULES.items():
        evidence = rule(row)
        if evidence is not None:
            found[code] = evidence
    return found


# ---------------------------------------------------------------------------
# Classification: dominant category and severity
# ---------------------------------------------------------------------------

# Frozen precedence (decision 3), restricted to the implemented rules:
# position (F1, F3, F4), then hierarchy (F2), then presentation (F5).
PRECEDENCE = ["F1", "F3", "F4", "F2", "F5"]

# The catalogue's own category names, written into DetectionResult.pattern_type (decision 10).
CATEGORY_NAMES = {
    "F1": "F1_XPATH_ABS", "F2": "F2_CSS_XPATH_CHAIN", "F3": "F3_POSITIONAL_SEL",
    "F4": "F4_POSITIONAL_API", "F5": "F5_GENERATED_CLASS",
}

# Silent failures (the test may act on the wrong element and still pass) are high;
# loud failures (element not found) are medium (decision 4).
SILENT_FAILURES = {"F1", "F3", "F4"}


@dataclass
class Classification:
    """The verdict for one fragile locator row."""
    category: str                 # dominant mechanism as a catalogue name, e.g. 'F4_POSITIONAL_API'
    severity: str                 # 'high' or 'medium'
    mechanisms: Dict[str, str]    # every mechanism found, in precedence order, with its evidence

    @property
    def secondary(self) -> Optional[str]:
        """Next mechanism in precedence order (debug output only, not validated)."""
        codes = list(self.mechanisms)
        return CATEGORY_NAMES[codes[1]] if len(codes) > 1 else None


def dominant_mechanism(codes) -> Optional[str]:
    """The first of these mechanism codes in precedence order; None if none is in scope.

    Also used to derive the in-scope ground truth from the catalogue's mechanisms.
    """
    return next((code for code in PRECEDENCE if code in codes), None)


def classify(row: LocatorOccurrence) -> Optional[Classification]:
    """Run all rules on a row. None if the locator is not fragile (no mechanism in scope)."""
    found = find_mechanisms(row)
    dominant = dominant_mechanism(found)
    if dominant is None:
        return None
    ordered = {code: found[code] for code in PRECEDENCE if code in found}
    return Classification(
        category=CATEGORY_NAMES[dominant],
        severity="high" if dominant in SILENT_FAILURES else "medium",
        mechanisms=ordered,
    )


# ---------------------------------------------------------------------------
# Debug listing: python src/fragile_rules.py <file-or-folder>
# Every locator, robust ones included, with all mechanisms and their evidence.
# ---------------------------------------------------------------------------

def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python src/fragile_rules.py <file-or-folder>")
    rows, _ = extract_path(sys.argv[1])
    fragile = 0
    for row in rows:
        verdict = classify(row)
        place = f"{row.file.replace(chr(92), '/').split('/')[-1]}:{row.line}"
        print(f"{place}  {' '.join(row.expression.split())}")
        if verdict is None:
            print("    robust")
            continue
        fragile += 1
        print(f"    {verdict.category} [{verdict.severity}]")
        for code, evidence in verdict.mechanisms.items():
            print(f"      {code}: {evidence}")
    print(f"\nLocators: {len(rows)}   Fragile: {fragile}")


if __name__ == "__main__":
    main()

