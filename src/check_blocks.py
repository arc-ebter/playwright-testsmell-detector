"""Edge-case check for block_extractor.py. Run from src/: python check_blocks.py"""

from block_extractor import extract_code

code = '''
test.describe.skip('group', () => {
  test.beforeEach(async ({ page }) => { console.log('hook') })
  test('a', async ({ page }) => {})
  test.fixme('b', async () => { test.skip(true, 'not here') })
  test.skip(({ browserName }) => browserName !== 'chromium', 'reason')
  test.step('not a test', async () => {})
  test('c', async () => {}, { reason: 'options after the body' })
})
'''

tokens, tests, hooks = extract_code(code)
for t in tests:
    print(t.line, t.kind, t.title, t.skipped, tokens[t.body_start].value, tokens[t.body_end].value)
for h in hooks:
    print(h.line, h.name, h.body_end - h.body_start - 1, "tokens in body")