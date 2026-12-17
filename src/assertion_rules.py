"""Missing Assertion rules (definition v1.2).

Module 1: facts about the whole test file, read once per file
  * which names come from another file             (origin rule 1)
  * which variables hold `new ImportedClass(...)`  (origin rule 2)
  * which names stand for `expect`                 (E1, expect.configure aliases)
  * where each same-file function body is          (E2, helper chains)

Module 2: reading one test body
  * which test parameters are custom fixtures        (origin rule 3)
  * which tokens run in the browser, not in the test (evaluate callbacks)
  * every call in the body, with the root of its chain
  * whether an expect(...) call has a matcher         (E1 or expect_no_matcher)

Module 3: judging one test
  * evidence, first that applies: E1 > E2 > E3 > E4  -> not smelly
  * otherwise category, first that applies: MA3 > MA2 > MA1, with its pattern

No data-flow or scope analysis: a name is looked up by its text only, the
same policy as locator_extractor.py. A variable assigned in a hook is
therefore known in every test of the file. Test bodies are read only through
block_extractor.body_range(). Token ranges are half-open, like Python slices:
(start, end) means tokens[start:end], so `end` itself is not in the range.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from block_extractor import body_range
from locator_extractor import (CLOSERS, DECLARATION_KEYWORDS, OPENERS,
                               assigned_name, find_closing, split_arguments, unquote)
from tokenizer import Token


# ---------------------------------------------------------------------------
# What the rules recognise
# ---------------------------------------------------------------------------

# Imports from these modules are never "another file" for the smell.
PLAYWRIGHT_MODULES = {"@playwright/test", "playwright", "playwright-core"}
ASSERTION_MODULES = {"assert", "assert/strict", "chai"}             # E4_OTHER_ASSERTION
NODE_BUILTINS = {
    "assert", "buffer", "child_process", "console", "crypto", "dns", "events", "fs",
    "http", "https", "module", "net", "os", "path", "perf_hooks", "process",
    "querystring", "readline", "stream", "timers", "url", "util", "vm",
    "worker_threads", "zlib",
}
PLAYWRIGHT_NAMES = {"test", "expect"}    # never external, whichever file they are imported from

# A line break after one of these tokens does not end an expression.
CONTINUES = {
    ".", "?.", "=>", "=", ",", "(", "[", "{", "+", "-", "*", "/", "%", "&&", "||", "??",
    "?", ":", "==", "===", "!=", "!==", "<", ">", "<=", ">=", "!", "await", "return", "new",
}

# Fixtures Playwright provides itself (definition v1.2, origin rule 3). Any
# other name in the test's { ... } parameter is a custom fixture.
BUILTIN_FIXTURES = {"page", "context", "browser", "request", "browserName"}

# Callbacks passed to these methods run inside the browser page, so an
# expect(...) written there is not an assertion of the test.
BROWSER_METHODS = {"evaluate", "evaluateAll", "evaluateHandle", "$eval", "$$eval", "addInitScript"}

# expect.<name>(...) forms that start an assertion; expect.configure,
# expect.extend, expect.any ... do not.
EXPECT_STARTS = {"soft", "poll"}

PAIRS = {")": "(", "]": "[", "}": "{"}

# Name prefixes (definition v1.2). A prefix matches at a camelCase word boundary
# and ignores case: verifyHome, Verify, check_all match; checkout does not.
ASSERTION_PREFIXES = ("expect", "verify", "assert", "check", "validate", "should", "ensure")   # E3
SETUP_PREFIXES = ("stub", "mock", "setup", "seed", "route", "login")      # never MA3, fixed list

# Condition-based waits (MA2 pattern 'wait'). waitFor is the locator method.
WAIT_METHODS = {"waitForURL", "waitForSelector", "waitForResponse", "waitForFunction", "waitFor"}


# ---------------------------------------------------------------------------
# Result objects
# ---------------------------------------------------------------------------

@dataclass
class Verdict:
    """The judgement for one test. evidence is set when it is NOT smelly."""
    evidence: Optional[str] = None     # 'E1_EXPECT', 'E2_SAME_FILE_HELPER', ...
    category: Optional[str] = None     # 'MA1_NO_CHECK', 'MA2_WEAK_CHECK', 'MA3_HIDDEN_CHECK'
    pattern: Optional[str] = None      # 'actions_only', 'wait', 'external_call', ...
    detail: str = ""                   # the call that decided it, for the report message


@dataclass
class FileFacts:
    imports: Dict[str, str] = field(default_factory=dict)      # local name -> module it comes from
    helpers: Set[str] = field(default_factory=set)             # imported names that count as another file
    asserters: Set[str] = field(default_factory=set)           # names imported from assert / chai
    objects: Set[str] = field(default_factory=set)             # variables holding new ImportedClass(...)
    expect_names: Set[str] = field(default_factory=set)        # 'expect' plus expect.configure aliases
    functions: Dict[str, Tuple[int, int]] = field(default_factory=dict)  # same-file function -> body range


@dataclass
class Call:
    """One call in a test body, e.g.  detail.header.clickIndex(2)."""
    index: int             # token index of the called name ('clickIndex')
    name: str              # the called name
    root: Optional[str]    # first name of the chain ('detail'); the name itself for a plain call;
                           # None when the chain starts at something else, e.g. a string
    member: bool           # True for x.name(...), False for name(...)


# ---------------------------------------------------------------------------
# Module 1, set 1: imports
# ---------------------------------------------------------------------------

def module_kind(spec: str) -> str:
    """Classify an import source as 'playwright', 'assertion', 'node', 'data' or 'other'."""
    name = spec[len("node:"):] if spec.startswith("node:") else spec
    if name.endswith(".json"):
        return "data"                    # a JSON file holds data, never code
    if name in PLAYWRIGHT_MODULES or name.startswith("@playwright/"):
        return "playwright"
    if name in ASSERTION_MODULES:
        return "assertion"
    if name.split("/")[0] in NODE_BUILTINS:
        return "node"
    return "other"                       # relative files and npm packages


def destructured_names(tokens: List[Token], open_index: int, close_index: int) -> List[str]:
    """Local names bound by a pattern such as { a, b: c, d = 1, ...rest }."""
    names: List[str] = []
    for first, end in split_arguments(tokens, open_index + 1, close_index):
        k = first
        if tokens[k].value == "...":
            k += 1                                       # ...rest
        if k + 1 < end and tokens[k + 1].value == ":":
            k += 2                                       # { key: localName }
        if k < end and tokens[k].type == "Identifier":
            names.append(tokens[k].value)
    return names


def es_import(tokens: List[Token], k: int) -> Tuple[List[str], str]:
    """Names and module of  import a, { b, c as d }, * as e from 'module'."""
    if k + 1 >= len(tokens) or tokens[k + 1].value in ("(", "."):
        return [], ""                                    # import('x') or import.meta
    names: List[str] = []
    j = k + 1
    while j < len(tokens):
        token = tokens[j]
        if token.type == "String":                       # ... from 'module'
            return names, unquote(token.value)
        if token.value == ";":
            break
        if token.value == "as" and j + 1 < len(tokens):
            if names and tokens[j - 1].type == "Identifier" and names[-1] == tokens[j - 1].value:
                names.pop()                              # { c as d }: only d is a local name
            names.append(tokens[j + 1].value)
            j += 2
            continue
        if token.type == "Identifier" and token.value != "from":
            names.append(token.value)
        j += 1
    return [], ""


def require_import(tokens: List[Token], k: int) -> Tuple[List[str], str]:
    """Names and module of  const a = require('m')  or  const { b, c: d } = require('m')."""
    if k + 1 >= len(tokens):
        return [], ""
    target = tokens[k + 1]
    if target.value == "{":
        close = find_closing(tokens, k + 1)
        if close < 0:
            return [], ""
        names = destructured_names(tokens, k + 1, close)
        equals = close + 1
    elif target.type == "Identifier":
        names = [target.value]
        equals = k + 2
    else:
        return [], ""
    if (equals + 3 < len(tokens) and tokens[equals].value == "="
            and tokens[equals + 1].value == "require" and tokens[equals + 2].value == "("
            and tokens[equals + 3].type == "String"):
        return names, unquote(tokens[equals + 3].value)
    return [], ""


def read_imports(tokens: List[Token]) -> Dict[str, str]:
    """Map every imported local name to the module it comes from."""
    imports: Dict[str, str] = {}
    for k, token in enumerate(tokens):
        if token.type == "Keyword" and token.value == "import":
            names, module = es_import(tokens, k)
        elif token.value in DECLARATION_KEYWORDS and token.type in ("Keyword", "Identifier"):
            names, module = require_import(tokens, k)
        else:
            continue
        for name in names:
            imports[name] = module
    return imports


# ---------------------------------------------------------------------------
# Module 1, set 2: objects, expect aliases, same-file functions
# ---------------------------------------------------------------------------

def find_objects(tokens: List[Token], helpers: Set[str]) -> Set[str]:
    """Variables assigned  new ImportedClass(...)  anywhere in the file (origin rule 2).

    The object must be the whole value: in  r = await new AxeBuilder({ page }).analyze()
    r holds what analyze() returns, not the object, so r is not recorded.
    """
    objects: Set[str] = set()
    for k in range(len(tokens) - 1):
        if not (tokens[k].type == "Keyword" and tokens[k].value == "new" and tokens[k + 1].value in helpers):
            continue
        j = k + 2
        while j + 1 < len(tokens) and tokens[j].value == "." and tokens[j + 1].type == "Identifier":
            j += 2                                       # new pages.LoginPage(...)
        if j < len(tokens) and tokens[j].value == "(":
            j = find_closing(tokens, j) + 1              # token after the arguments
            if 0 < j < len(tokens) and tokens[j].value in (".", "?.", "(", "["):
                continue                                 # new X(...).method(): the result is stored
        name = assigned_name(tokens, k)                  # also  let x; ... x = new Page(page)  in a hook
        if name:
            objects.add(name)
    return objects


def find_expect_aliases(tokens: List[Token]) -> Set[str]:
    """'expect' plus every  NAME = expect.configure(...)  in the file."""
    names = {"expect"}
    for k in range(len(tokens) - 2):
        if tokens[k].value == "expect" and tokens[k + 1].value == "." and tokens[k + 2].value == "configure":
            name = assigned_name(tokens, k)
            if name:
                names.add(name)
    return names


def expression_end(tokens: List[Token], start: int) -> int:
    """End (exclusive) of an arrow function's expression body, e.g.  x => expect(x).toBeVisible()

    Stops at ';' or ',' at bracket depth 0, at a closing bracket that was not
    opened inside the body, or at a line break that starts a new statement.
    """
    k = start
    while k < len(tokens):
        token = tokens[k]
        new_line = k > start and token.line > tokens[k - 1].line
        if new_line and tokens[k - 1].value not in CONTINUES and token.value not in (".", "?."):
            return k
        if token.type == "Punctuator" and (token.value in (";", ",") or token.value in CLOSERS):
            return k
        if (token.type == "Punctuator" and token.value in OPENERS) or (
                token.type == "Template" and token.value.endswith("${")):
            close = find_closing(tokens, k)
            if close < 0:
                return len(tokens)
            k = close
        k += 1
    return k


def function_body(tokens: List[Token], k: int) -> Tuple[int, int]:
    """Body range of a function whose parameter list ends just before index k, or (-1, -1).

    tokens[k] is '{' for  function f(...) { }  and '=>' for an arrow function.
    """
    if k < len(tokens) and tokens[k].value == "=>":
        k += 1
        if k < len(tokens) and tokens[k].value != "{":
            return k, expression_end(tokens, k)          # x => expression
    if k < len(tokens) and tokens[k].value == "{":
        close = find_closing(tokens, k)
        if close > k:
            return k + 1, close                          # the tokens between { and }
    return -1, -1


def find_functions(tokens: List[Token]) -> Dict[str, Tuple[int, int]]:
    """Same-file functions: name -> (start, end) of the body tokens.

    Recognised forms:
      function f(...) { }              async function f(...) { }
      const f = function (...) { }     const f = async (...) => { }
      const f = x => expression        let f; ... f = (...) => { }
    """
    n = len(tokens)
    functions: Dict[str, Tuple[int, int]] = {}
    for k, token in enumerate(tokens):
        name, after_params = None, -1

        if token.type == "Keyword" and token.value == "function":
            j = k + 1
            if j < n and tokens[j].value == "*":
                j += 1                                   # function* generator
            own_name = tokens[j].value if j < n and tokens[j].type == "Identifier" else None
            if own_name:
                j += 1
            before = k - 1 if k > 0 and tokens[k - 1].value == "async" else k
            name = assigned_name(tokens, before) or own_name    # const f = function g() -> f
            if j < n and tokens[j].value == "(":
                after_params = find_closing(tokens, j) + 1

        elif (token.type == "Identifier" and k + 2 < n and tokens[k + 1].value == "="
              and (k == 0 or tokens[k - 1].value not in (".", "?."))):
            j = k + 2
            if tokens[j].value == "async" and j + 1 < n and tokens[j + 1].value != "=>":
                j += 1                                   # = async (...) =>   or   = async x =>
            if tokens[j].value == "(":
                after_params = find_closing(tokens, j) + 1
            elif tokens[j].type == "Identifier":
                after_params = j + 1                     # = x => ...
            if 0 < after_params < n and tokens[after_params].value == "=>":
                name = token.value

        if name and after_params > 0:
            start, end = function_body(tokens, after_params)
            if start >= 0:
                functions[name] = (start, end)
    return functions


def read_file_facts(tokens: List[Token]) -> FileFacts:
    """Collect everything the Missing Assertion rules need to know about the whole file."""
    imports = read_imports(tokens)
    helpers = {name for name, module in imports.items()
               if module_kind(module) == "other" and name not in PLAYWRIGHT_NAMES}
    asserters = {name for name, module in imports.items() if module_kind(module) == "assertion"}
    return FileFacts(
        imports=imports,
        helpers=helpers,
        asserters=asserters,
        objects=find_objects(tokens, helpers),
        expect_names=find_expect_aliases(tokens),
        functions=find_functions(tokens),
    )


# ---------------------------------------------------------------------------
# Small helper
# ---------------------------------------------------------------------------

def find_opening(tokens: List[Token], close_index: int) -> int:
    """Index of the bracket that opens the one at close_index, or -1 (find_closing backwards)."""
    closer = tokens[close_index].value
    opener = PAIRS.get(closer)
    depth = 0
    for k in range(close_index, -1, -1):
        token = tokens[k]
        if token.type != "Punctuator":
            continue
        if token.value == closer:
            depth += 1
        elif token.value == opener:
            depth -= 1
            if depth == 0:
                return k
    return -1


# ---------------------------------------------------------------------------
# Module 2: reading one test body
# ---------------------------------------------------------------------------

def custom_fixtures(tokens: List[Token], test) -> Set[str]:
    """Names in the test's first parameter { ... } that are not built-in fixtures.

    async ({ page, openPage }, testInfo) => { ... }   ->   {'openPage'}
    """
    k = test.body_start - 1
    if tokens[k].value == "=>":
        k -= 1                                     # arrow function
    if tokens[k].value != ")":
        return set()                               # page => ... : no destructuring
    open_index = find_opening(tokens, k)
    if open_index < 0 or tokens[open_index + 1].value != "{":
        return set()                               # () => ...  or  (page) => ...
    close = find_closing(tokens, open_index + 1)
    names = destructured_names(tokens, open_index + 1, close)
    return {name for name in names if name not in BUILTIN_FIXTURES}


def browser_code(tokens: List[Token], start: int, end: int) -> Set[int]:
    """Token indices inside the arguments of  x.evaluate(...),  x.$eval(...), ..."""
    inside: Set[int] = set()
    for k in range(start + 1, end - 1):
        if (tokens[k].value in BROWSER_METHODS and tokens[k - 1].value in (".", "?.")
                and tokens[k + 1].value == "("):
            close = find_closing(tokens, k + 1)
            if close > k:
                inside.update(range(k + 2, close))
    return inside


def chain_root(tokens: List[Token], k: int) -> int:
    """Index of the first name of the chain that ends at the name tokens[k], or -1.

    page.locator('#a').first().click   ->  index of 'page'
    rows[0].click                       ->  index of 'rows'
    'a,b'.split                         ->  -1  (the chain starts at a string)
    """
    j = k
    while j >= 2 and tokens[j - 1].value in (".", "?."):
        before = tokens[j - 2]
        if before.type == "Identifier" or before.value == "this":
            j -= 2                                  # x.name
        elif before.value in (")", "]") and before.type == "Punctuator":
            opening = find_opening(tokens, j - 2)   # f(...).name   or   x[0].name
            if opening < 1 or tokens[opening - 1].type != "Identifier":
                return -1                           # (await x).name
            j = opening - 1
        else:
            return -1
    return j if tokens[j].type == "Identifier" or tokens[j].value == "this" else -1


def find_calls(tokens: List[Token], start: int, end: int, skip: Set[int]) -> List[Call]:
    """Every call  name(...)  or  x.y.name(...)  in tokens[start:end], except constructors.

    Tokens in 'skip' (browser code) are ignored.
    """
    calls: List[Call] = []
    for k in range(start, end - 1):
        token = tokens[k]
        if k in skip or token.type != "Identifier" or tokens[k + 1].value != "(":
            continue
        if token.value == "async" or (k > 0 and tokens[k - 1].value == "function"):
            continue                                # async () => ...,  function f() {}
        member = k > 0 and tokens[k - 1].value in (".", "?.")
        root_index = chain_root(tokens, k) if member else k

        if root_index > 0 and tokens[root_index - 1].value == "new":
            m = root_index                          # new X(...)  or  new ns.X(...): a constructor,
            while m + 2 <= k and tokens[m + 1].value == "." and tokens[m + 2].type == "Identifier":
                m += 2                              # not a call (decision b); but the method in
            if m == k:                              # new X(...).analyze() is a call
                continue

        root = tokens[root_index].value if root_index >= 0 else None
        calls.append(Call(index=k, name=token.value, root=root, member=member))
    return calls


def expect_kind(tokens: List[Token], call: Call, expect_names: Set[str]) -> Optional[str]:
    """'matcher', 'no_matcher', or None if the call does not start an assertion.

    expect(x).toBeVisible()     -> 'matcher'      expect(x)         -> 'no_matcher'
    expect.poll(f).toBe(1)      -> 'matcher'      expect.configure  -> None
    softExpect(x).not.toBe(1)   -> 'matcher'      (alias from expect.configure)
    """
    plain = not call.member and call.name in expect_names
    started = (call.member and call.root in expect_names and call.name in EXPECT_STARTS
               and tokens[call.index - 2].value == call.root)          # directly expect.soft(
    if not (plain or started):
        return None
    close = find_closing(tokens, call.index + 1)
    if close < 0:
        return "no_matcher"
    j = close + 1
    names = 0
    while j + 1 < len(tokens) and tokens[j].value in (".", "?.") and tokens[j + 1].type == "Identifier":
        j += 2                                      # .not  .resolves  .toBe
        names += 1
    has_call = j < len(tokens) and tokens[j].value == "("
    return "matcher" if names and has_call else "no_matcher"


# ---------------------------------------------------------------------------
# Module 3: judging one test
# ---------------------------------------------------------------------------

def has_prefix(name: str, prefixes: Tuple[str, ...]) -> bool:
    """True if name starts with one of the prefixes at a camelCase word boundary."""
    lower = name.lower()
    for prefix in prefixes:
        if lower.startswith(prefix):
            rest = name[len(prefix):]
            if rest == "" or not rest[0].islower():
                return True                     # verify, verifyHome, check_all; not checkout
    return False


def is_external(call: Call, facts: FileFacts, fixtures: Set[str]) -> bool:
    """Origin rule: a call into another file (import, object of an imported class, custom fixture)."""
    if call.member:
        return call.root in facts.helpers or call.root in facts.objects or call.root in fixtures
    return call.name in facts.helpers or call.name in fixtures


def find_evidence(tokens: List[Token], start: int, end: int, facts: FileFacts,
                  fixtures: Set[str], visited: Set[str]) -> Optional[Tuple[str, str]]:
    """(evidence code, deciding call) for tokens[start:end], or None. Order: E1 > E2 > E3 > E4.

    E2 follows same-file functions to any depth; 'visited' holds the functions already
    looked at, so each is read once and recursion cannot loop.
    """
    skip = browser_code(tokens, start, end)
    calls = find_calls(tokens, start, end, skip)

    for call in calls:                                                   # E1
        if expect_kind(tokens, call, facts.expect_names) == "matcher":
            return "E1_EXPECT", call.name
    for call in calls:                                                   # E2
        if not call.member and call.name in facts.functions and call.name not in visited:
            visited.add(call.name)
            body_start, body_end = facts.functions[call.name]
            if find_evidence(tokens, body_start, body_end, facts, set(), visited):
                return "E2_SAME_FILE_HELPER", call.name
    for call in calls:                                                   # E3
        if is_external(call, facts, fixtures) and has_prefix(call.name, ASSERTION_PREFIXES):
            return "E3_NAMED_HELPER", call.name
    for call in calls:                                                   # E4: assert / chai
        if (call.root if call.member else call.name) in facts.asserters:
            return "E4_OTHER_ASSERTION", call.name
    for k in range(start, end):                                          # E4: throw
        if k not in skip and tokens[k].type == "Keyword" and tokens[k].value == "throw":
            return "E4_OTHER_ASSERTION", "throw"
    return None


def find_category(tokens: List[Token], calls: List[Call], facts: FileFacts,
                  fixtures: Set[str], empty: bool) -> Tuple[str, str, str]:
    """(category, pattern, deciding call) of a smelly test, from its own body only.

    Order: MA3 > MA2 (expect_no_matcher > wait > screenshot) > MA1.
    """
    for call in calls:
        if is_external(call, facts, fixtures) and not has_prefix(call.name, SETUP_PREFIXES):
            return "MA3_HIDDEN_CHECK", "external_call", call.name
    for call in calls:
        if expect_kind(tokens, call, facts.expect_names) == "no_matcher":
            return "MA2_WEAK_CHECK", "expect_no_matcher", call.name
    for call in calls:
        if call.member and call.name in WAIT_METHODS:
            return "MA2_WEAK_CHECK", "wait", call.name
    for call in calls:
        if call.member and call.name == "screenshot":
            return "MA2_WEAK_CHECK", "screenshot", call.name
    if empty:
        return "MA1_NO_CHECK", "empty_body", ""
    return "MA1_NO_CHECK", "actions_only", ""


def classify_test(tokens: List[Token], test, facts: FileFacts) -> Verdict:
    """Judge one test: evidence if it has an assertion, otherwise category and pattern."""
    start, end = body_range(tokens, test)
    fixtures = custom_fixtures(tokens, test)

    evidence = find_evidence(tokens, start, end, facts, fixtures, visited=set())
    if evidence:
        return Verdict(evidence=evidence[0], detail=evidence[1])

    calls = find_calls(tokens, start, end, browser_code(tokens, start, end))
    category, pattern, detail = find_category(tokens, calls, facts, fixtures, empty=(start == end))
    return Verdict(category=category, pattern=pattern, detail=detail)
