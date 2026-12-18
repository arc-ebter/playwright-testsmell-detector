"""Give every console call of a test file one label (Redundant Print definition v1).

The rules judge where a call is, not what it says. The questions of definition
section 3 are asked in order and the first Yes wins:

  N4_OUTSIDE        outside every test and hook body?           not a smell
  N2_BROWSER        in a callback of page.evaluate and similar? not a smell
  N1_LISTENER       in an .on(...) / .once(...) callback?       not a smell
  N3_CI_COMMAND     does the text start with '::notice' etc.?   not a smell
  RP3_CATCH_PRINT   in a catch block or .catch(...) callback?   smell
  RP2_HOOK_PRINT    in a hook body?                             smell
  RP1_TEST_PRINT    everything else in a test body              smell
"""

import re
from dataclasses import dataclass
from typing import List, Set

from assertion_rules import BROWSER_METHODS
from block_extractor import HookBlock, body_range, first_function
from locator_extractor import find_closing, split_arguments
from tokenizer import Token

PRINT_METHODS = {"log", "info", "debug", "warn", "error", "table", "dir", "trace"}   # R1
LISTENER_METHODS = {"on", "once"}                                                    # R4

# R5: a string or template that starts with '::' and a command name, e.g. '::notice title=GPU::...'
CI_COMMAND = re.compile(r"['\"`]::[A-Za-z]")


@dataclass
class PrintCall:
    """One console call and its label."""
    line: int        # line of the word 'console'
    method: str      # 'log', 'error', ...
    label: str       # 'RP1_TEST_PRINT', 'N1_LISTENER', ...


def is_print_call(tokens: List[Token], i: int) -> bool:
    """Do the tokens from i on read:  console . log (   ?"""
    return (i + 3 < len(tokens)
            and tokens[i].value == "console"
            and tokens[i + 1].value == "."
            and tokens[i + 2].value in PRINT_METHODS
            and tokens[i + 3].value == "(")


def callback_positions(tokens: List[Token], start: int, end: int, methods: Set[str]) -> Set[int]:
    """Token positions inside the function passed to  x.method(...),  for these method names."""
    inside: Set[int] = set()
    for k in range(start + 1, end - 1):
        if tokens[k].value in methods and tokens[k - 1].value == "." and tokens[k + 1].value == "(":
            args = split_arguments(tokens, k + 2, find_closing(tokens, k + 1))
            body = first_function(tokens, args)
            if body is not None:
                inside.update(range(body[0], body[1] + 1))
    return inside


def catch_positions(tokens: List[Token], start: int, end: int) -> Set[int]:
    """Token positions inside  catch (error) { ... },  catch { ... }  and  .catch(error => ...)."""
    inside = callback_positions(tokens, start, end, {"catch"})
    for k in range(start, end):
        if tokens[k].value == "catch" and tokens[k - 1].value == "}":
            opening = k + 1
            if tokens[opening].value == "(":                       # skip the (error) part
                opening = find_closing(tokens, opening) + 1
            inside.update(range(opening, find_closing(tokens, opening) + 1))
    return inside


def label_block(tokens: List[Token], block) -> List[tuple]:
    """(position, label) of every console call in the body of one test or hook."""
    start, end = body_range(tokens, block)
    calls = [i for i in range(start, end) if is_print_call(tokens, i)]
    if not calls:
        return []                                                  # most tests print nothing

    browser = callback_positions(tokens, start, end, BROWSER_METHODS)
    listener = callback_positions(tokens, start, end, LISTENER_METHODS)
    catch = catch_positions(tokens, start, end)

    labelled = []
    for i in calls:
        if i in browser:
            label = "N2_BROWSER"
        elif i in listener:
            label = "N1_LISTENER"
        elif CI_COMMAND.match(tokens[i + 4].value):                # first token after the '('
            label = "N3_CI_COMMAND"
        elif i in catch:
            label = "RP3_CATCH_PRINT"
        elif isinstance(block, HookBlock):
            label = "RP2_HOOK_PRINT"
        else:
            label = "RP1_TEST_PRINT"
        labelled.append((i, label))
    return labelled


def label_prints(tokens: List[Token], tests: list, hooks: list) -> List[PrintCall]:
    """Every console call of a file with its label, in source order."""
    labels = {}
    for block in tests + hooks:
        labels.update(label_block(tokens, block))
    return [PrintCall(tokens[i].line, tokens[i + 2].value, labels.get(i, "N4_OUTSIDE"))
            for i in range(len(tokens)) if is_print_call(tokens, i)]


def is_smell(call: PrintCall) -> bool:
    """RP labels are findings, N labels are not."""
    return call.label.startswith("RP")
