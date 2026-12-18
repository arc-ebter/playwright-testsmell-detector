// Hand-written cases for Redundant Print (definition v1, section 7).
// Every console call carries its expected label in a comment at the end of the line.
// check_print_rules.py compares these comments with the labels of print_rules.py.
import { test, expect } from '@playwright/test';

console.log('file level');                                          // expect: N4_OUTSIDE

function helper(value) {
  console.log('in a helper', value);                                // expect: N4_OUTSIDE
}

test.describe('prints', () => {
  console.log('describe body');                                     // expect: N4_OUTSIDE

  // ---- hooks ----
  test.beforeAll(async () => {
    console.log('before all');                                      // expect: RP2_HOOK_PRINT
  });

  test.beforeEach(async ({ page }) => {
    console.log('before each');                                     // expect: RP2_HOOK_PRINT
    page.on('console', (message) => {
      console.log(message.text());                                  // expect: N1_LISTENER
    });
    page.once('dialog', (dialog) => console.warn(dialog.type()));   // expect: N1_LISTENER
    try {
      await page.goto('/');
    } catch (error) {
      console.error(error);                                         // expect: RP3_CATCH_PRINT
    }
  });

  test.afterEach(() => console.info('after each'));                 // expect: RP2_HOOK_PRINT

  test.afterAll(async () => {
    console.log('after all');                                       // expect: RP2_HOOK_PRINT
  });

  // ---- tests ----
  test('all eight methods', async () => {
    console.log(1);                                                 // expect: RP1_TEST_PRINT
    console.info(2);                                                // expect: RP1_TEST_PRINT
    console.debug(3);                                               // expect: RP1_TEST_PRINT
    console.warn(4);                                                // expect: RP1_TEST_PRINT
    console.error(5);                                               // expect: RP1_TEST_PRINT
    console.table([6]);                                             // expect: RP1_TEST_PRINT
    console.dir({ seven: 7 });                                      // expect: RP1_TEST_PRINT
    console.trace();                                                // expect: RP1_TEST_PRINT
    console.time('not an output method');
    console.assert(true, 'not an output method');
  });

  test('expression body', () => console.log('x'));                  // expect: RP1_TEST_PRINT

  test.skip('skipped test', async () => {
    console.log('still a finding');                                 // expect: RP1_TEST_PRINT
  });

  test('steps, inner functions and several lines', async () => {
    await test.step('a step', async () => {
      console.log('in a step');                                     // expect: RP1_TEST_PRINT
    });
    const inner = (x) => {
      console.log(x);                                               // expect: RP1_TEST_PRINT
    };
    [1, 2].forEach((n) => inner(n));
    console.log(                                                    // expect: RP1_TEST_PRINT
      'one call',
      'on several lines',
    );
  });

  test('browser code', async ({ page }) => {
    await page.addInitScript(() => { console.log('a'); });          // expect: N2_BROWSER
    await page.evaluate(() => {
      console.log('b');                                             // expect: N2_BROWSER
    });
    await page.evaluateHandle(() => console.log('c'));              // expect: N2_BROWSER
    await page.locator('li').evaluateAll(() => console.log('d'));   // expect: N2_BROWSER
    await page.$eval('#a', () => console.log('e'));                 // expect: N2_BROWSER
    await page.$$eval('li', () => console.log('f'));                // expect: N2_BROWSER
    await page.evaluate(() => {
      try { go(); } catch (e) { console.log(e); }                   // expect: N2_BROWSER
    });
    const size = await page.evaluate(() => window.innerWidth);
    console.log(size);                                              // expect: RP1_TEST_PRINT
  });

  test('catch', async ({ page }) => {
    try {
      await page.goto('/');
      console.log('in try, not in catch');                          // expect: RP1_TEST_PRINT
    } catch {
      console.log('catch without a name');                          // expect: RP3_CATCH_PRINT
    } finally {
      console.log('in finally');                                    // expect: RP1_TEST_PRINT
    }
    await page.click('#a').catch((e) => console.error(e));          // expect: RP3_CATCH_PRINT
    page.on('close', () => {
      try { go(); } catch (e) { console.error(e); }                 // expect: N1_LISTENER
    });
  });

  test('CI output', async () => {
    console.log('::notice title=GPU::found');                       // expect: N3_CI_COMMAND
    console.log("::warning::" + 'slow');                            // expect: N3_CI_COMMAND
    console.log(`::error::${process.pid}`);                         // expect: N3_CI_COMMAND
    console.log(':: only colons');                                  // expect: RP1_TEST_PRINT
    console.log('see ::notice');                                    // expect: RP1_TEST_PRINT
    if (process.env.CI) console.log('ordinary print on CI');        // expect: RP1_TEST_PRINT
  });

  test('a title with console.log(1)', async ({ page }) => {
    // console.log('in a comment');
    /* console.log('in a block comment'); */
    const text = "console.log('in a string')";
    helper(text);
    expect(text).toContain('console');
  });
});
