// Hand-written cases for the Long Test counting rules (definition v1, R1-R5).
// Expected values: tests/check_long_test_rules.py. Do not reformat this file.
import { test, expect } from '@playwright/test';

// ---- R1: which lines belong to the body ----

test('block body on one line', async ({ page }) => { await page.goto('/'); });

test('expression body on one line', async ({ page }) => page.goto('/'));

test('expression body on three lines', async ({ page }) =>
  expect(
    page.locator('h1')
  ).toBeVisible());

test('multi-line declaration and options', async ({
  page,
  context,
}) => {
  await page.goto('/');
  await context.close();
}, { timeout: 1000 });

test('code on the brace lines', async ({ page }) => { await page.goto('/');
  await page.click('#a');
  await page.click('#b'); });

test.skip('skipped test is measured', async ({ page }) => {
  await page.goto('/');
});

// ---- R2, R3: which lines are code lines ----

test('comments and blank lines', async ({ page }) => {
  // comment only
  await page.goto('/'); // trailing comment

  /* block comment
     over two lines */
  await page.click('#a'); /* starts after code

     and ends here */
  /* before code */ await page.click('#b');
});

test('only comments', async () => {
  // nothing here
  /* test.step('not a step') */
});

test('multi-line statement and closing lines', async ({ page }) => {
  if (page.url()) {
    await page.click(
      '#a',
    );
  }
});

test('two statements on one line', async ({ page }) => {
  await page.goto('/'); await page.click('#a');
});

test('multi-line template strings', async ({ page }) => {
  const text = `first

    // not a comment
  last`;
  await page.fill('#a', `x ${text}
  y`);
});

test('expression body ending in a template', () => `one
two
three`);

// ---- R4: browser lines ----

test('browser: block callback', async ({ page }) => {
  await page.evaluate(() => {
    // comment
    window.a = 1;

    window.b = 2;
  });
});

test('browser: callback on the call line', async ({ page }) => {
  await page.evaluate(() => window.a);
  await page.evaluate(() => { window.a = 1; });
});

test('browser: expression on its own line', async ({ page }) => {
  const a = await page.evaluate(
    () => window.a,
  );
});

test('browser: expression shares first and last line', async ({ page }) => {
  const a = await page.locator('li').evaluateAll(items => items.map(item => {
    const text = item.textContent;
    return text.trim();
  }).filter(Boolean));
});

test('browser: parameters and arguments are test code', async ({ page }) => {
  await page.evaluate(
    (id) =>
      document
        .getElementById(id),
    'main',
  );
});

test('browser: all six methods', async ({ page }) => {
  await page.evaluate(() => {
    window.a = 1;
  });
  await page.locator('li').evaluateAll((items) => {
    items.pop();
  });
  await page.evaluateHandle(async function () {
    return document;
  });
  await page.$eval('#a', (element) => {
    element.remove();
  });
  await page.$$eval('li', (items) => {
    items.pop();
  });
  await page.addInitScript(() => {
    window.b = 2;
  });
});

test('browser: nested callbacks count once', async ({ page }) => {
  await page.evaluate(() => {
    const run = () => {
      frame.evaluate(() => {
        window.a = 1;
      });
    };
    run();
  });
});

test('browser: not a browser callback', async ({ page }) => {
  await page.addInitScript({
    path: 'b.js',
  });
  await page.evaluate(readState);
  await page.waitForFunction(() => {
    return window.ready;
  });
  evaluate(() => {
    compute();
  });
});

// ---- R5: steps ----

test('steps, one nested', async ({ page }) => {
  // test.step('in a comment')
  await test.step('outer', async () => {
    await page.goto('/');
    await test.step('inner', async () => {
      await page.click('#a');
    });
  });
});

// ---- R8: the threshold (more than 30) ----

test('exactly 30 lines', async ({ page }) => {
  await page.click('#b1');
  await page.click('#b2');
  await page.click('#b3');
  await page.click('#b4');
  await page.click('#b5');
  await page.click('#b6');
  await page.click('#b7');
  await page.click('#b8');
  await page.click('#b9');
  await page.click('#b10');
  await page.click('#b11');
  await page.click('#b12');
  await page.click('#b13');
  await page.click('#b14');
  await page.click('#b15');
  await page.click('#b16');
  await page.click('#b17');
  await page.click('#b18');
  await page.click('#b19');
  await page.click('#b20');
  await page.click('#b21');
  await page.click('#b22');
  await page.click('#b23');
  await page.click('#b24');
  await page.click('#b25');
  await page.click('#b26');
  await page.click('#b27');
  await page.click('#b28');
  await page.click('#b29');
  await page.click('#b30');
});

test('exactly 31 lines', async ({ page }) => {
  await page.click('#b1');
  await page.click('#b2');
  await page.click('#b3');
  await page.click('#b4');
  await page.click('#b5');
  await page.click('#b6');
  await page.click('#b7');
  await page.click('#b8');
  await page.click('#b9');
  await page.click('#b10');
  await page.click('#b11');
  await page.click('#b12');
  await page.click('#b13');
  await page.click('#b14');
  await page.click('#b15');
  await page.click('#b16');
  await page.click('#b17');
  await page.click('#b18');
  await page.click('#b19');
  await page.click('#b20');
  await page.click('#b21');
  await page.click('#b22');
  await page.click('#b23');
  await page.click('#b24');
  await page.click('#b25');
  await page.click('#b26');
  await page.click('#b27');
  await page.click('#b28');
  await page.click('#b29');
  await page.click('#b30');
  await page.click('#b31');
});
