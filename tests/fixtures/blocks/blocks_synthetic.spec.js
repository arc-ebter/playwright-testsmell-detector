// Synthetic fixture for block_extractor.py. Hand-written, not development or evaluation data.
const { test, expect } = require('@playwright/test');

test.beforeAll(async () => { console.log('once'); });

test.describe.skip('skipped group', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
  });

  test('block body', async ({ page }) => {
    await page.click('#a');
  });

  test('expression body', async ({ page }) => page.goto('/x'));

  test('empty body', async () => {});

  test('options after the body', async ({ page }) => {
    await page.reload();
  }, { tag: '@slow' });
});

test.skip('declared skip', async ({ page }) => {
  test.skip(true, 'conditional skip inside a body is not a row');
  await page.goto('/');
});

test.fixme('declared fixme', async () => {
  await Promise.resolve();
});

test.skip(({ browserName }) => browserName !== 'chromium', 'conditional skip, not a row');
test.fixme(true, 'conditional fixme, not a row');

test('steps and nesting', async ({ page }) => {
  await test.step('a step is not a row', async () => {
    const data = { a: { b: [1, 2] } };
    await page.fill('#q', `value ${data.a.b[0]} and ${`inner ${1}`}`);
  });
});

test.only('only', async () => { await expect(1).toBe(1); });
test.fail('fail', async () => { expect(1).toBe(2); });
test.fail.only('fail only', async () => { expect(1).toBe(2); });
test.slow('test.slow has no title-body form, not a row', async () => {});

test.afterEach(async () => {
  console.log('after');
});
test.afterAll('named hook', async () => { console.log('end'); });

test('ends in a template', () => `one
two`);
test.afterAll(() => `one
two`);
