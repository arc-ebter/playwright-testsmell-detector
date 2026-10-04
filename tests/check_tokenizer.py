"""Quick check of tokenizer.py against the Fragile Locator corpus.

Usage: python tests/check_tokenizer.py <corpus_dir>
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from helpers import read_arguments
from tokenizer import tokenize

corpus, _ = read_arguments("Check tokenizer.py on the corpus.", needs_truth=False)
files = sorted(corpus.glob("*.js"))

# 1. Every file tokenizes, and every token's line matches its offset.
total = 0
for file in files:
    code = file.read_text(encoding="utf-8")
    tokens = tokenize(code)
    total += len(tokens)
    for t in tokens:
        assert code.count("\n", 0, t.start) + 1 == t.line, (file.name, t)
print(f"Files tokenized: {len(files)}   Tokens: {total}")

# 2. The numeric separator in auth.spec.js keeps its original text.
code = (corpus / "auth.spec.js").read_text(encoding="utf-8")
for t in tokenize(code):
    if t.line == 17:
        print(t)

# 3. Comments are skipped.
sample = "page.click('#a'); // page.click('#b')\n/* page.click('#c') */ page.click('#d');"
print([t.value for t in tokenize(sample) if t.type == "String"])
