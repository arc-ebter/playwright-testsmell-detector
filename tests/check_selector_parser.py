"""Check selector_parser.py.

Part 1: known selectors and the steps they must produce.
Part 2: every selector string found in the corpus must parse.
(How the parsed facts match the catalogue labels is checked per rule in check_rules.py.)

Usage:
    python tests/check_selector_parser.py <corpus_dir>
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from helpers import read_arguments
from locator_extractor import extract_path
from selector_parser import format_selector, parse_selector, parse_step

CASES = [
    ("#login-form > button.submit",
     "css: descendant:#login-form | child:button.submit"),
    ("div:nth-child(7) > .css-b62m3t-container > .css-ackcql",
     "css: descendant:div:nth-child(7) | child:.css-b62m3t-container | child:.css-ackcql"),
    ('label:has-text("Event type") + select',
     'css: descendant:label:has-text("Event type") | next_sibling:select'),
    ("#\\37  > td:nth-child(8) > span",                       # CSS escape \37 means the character 7
     "css: descendant:#7 | child:td:nth-child(8) | child:span"),
    ("#cartCount, [data-cart-toggle]",
     "css: descendant:#cartCount | descendant:[data-cart-toggle]"),
    ("xpath=/html/body/div[2]/form/button",
     "xpath absolute: child:html | child:body | child:div[2] | child:form | child:button"),
    ("//div[contains(@class,'modal-body')]//div[2]",
     "xpath: descendant:div[class*=modal-body] | descendant:div[2]"),
    ('(//a[@href="#" and @class="dropdown-item"])[1]',
     "xpath result[1]: descendant:a[href=#][class=dropdown-item]"),
    ('xpath=ancestor::*[contains(@class,"block")][1]',
     "xpath: ancestor:*[class*=block][1]"),
    ("xpath=..",
     "xpath: parent:.."),
    ("//button[normalize-space(text())='Sign In']",
     "xpath: descendant:button{text}"),
    ("xpath=/html/body/mapml-viewer[1] >> css= div > a",
     "xpath absolute: child:html | child:body | child:mapml-viewer[1]  >>  css: descendant:div | child:a"),
    ("text=Available",
     "text: Available"),
    ("tool-${name}",
     "css: descendant:tool-${}"),
    ("//a | //b",
     "xpath: descendant:a | descendant:b"),
    ("/html/body",                                            # Playwright reads this as CSS, which fails
     "css UNPARSED: /html/body"),
    ("xpath=ancestor::",                                      # axis with nothing after it (was a crash)
     "xpath UNPARSED: ancestor::"),
    ("//TEXTAREA",                                            # names are lower-cased, like CSS
     "xpath: descendant:textarea"),
]


def check_cases() -> None:
    for text, expected in CASES:
        shown = format_selector(parse_selector(text))
        assert shown == expected, f"\n  selector: {text}\n  expected: {expected}\n  found:    {shown}"
    assert parse_selector("tool-${name}").dynamic
    quoted = parse_selector('text="a >> b" >> css=div')       # '>>' inside quotes does not split
    assert len(quoted.parts) == 2 and quoted.parts[0].body == '"a >> b"'
    union = parse_selector("//a | //b").parts[0].steps
    assert [s.first_in_chain for s in union] == [True, True]
    print(f"Known selectors: {len(CASES)} OK")


def check_corpus(corpus: Path) -> None:
    occurrences, _ = extract_path(str(corpus))
    parsed = {}
    for occurrence in occurrences:
        for step in occurrence.steps:
            selector = parse_step(step)
            if selector is not None:
                parsed[selector.raw] = selector
    failed = [s for s in parsed.values() if not s.ok]
    engines = {}
    for selector in parsed.values():
        for part in selector.parts:
            engines[part.engine] = engines.get(part.engine, 0) + 1
    print(f"Selector strings in corpus: {len(parsed)}   Not parsed: {len(failed)}   Parts by engine: {engines}")
    for selector in failed:
        print("  NOT PARSED:", selector.raw)


def main() -> None:
    corpus, _ = read_arguments("Check selector_parser.py on the corpus.", needs_truth=False)
    check_cases()
    check_corpus(corpus)


if __name__ == "__main__":
    main()
