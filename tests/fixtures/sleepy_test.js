const { test, expect } = require('@playwright/test');

// =============================================================
// Sleepy Test smell fixture
// Detector targets exactly 3 patterns:
//   1. page.waitForTimeout(...)  - hard-coded time wait
//   2. page.pause()              - debugger pause, blocks CI
//   3. sleep(number)             - generic numeric sleep call
//
// Lines marked  // SMELL  must be detected.
// Lines marked  // CLEAN  must NOT be detected (negative controls).
// =============================================================

test.describe('Sleepy test smell examples', () => {

  // --- Pattern 1 + Pattern 2: waitForTimeout and pause ---
  test('uses waitForTimeout and pause', async ({ page }) => {
    await page.goto('https://example.com');
    await page.waitForTimeout(2000);        // SMELL: waitForTimeout
    await page.click('button#submit');
    await page.waitForTimeout(3000);        // SMELL: waitForTimeout
    await page.pause();                     // SMELL: pause
    await expect(page.locator('#result')).toContainText('Done');
  });

  // --- Pattern 3: sleep(number) ---
  test('uses sleep with a number', async ({ page }) => {
    await page.goto('https://example.com');
    await sleep(2000);                      // SMELL: sleep(number)
    await page.click('button#next');
    await sleep(500);                       // SMELL: sleep(number)
    await expect(page.locator('h1')).toBeVisible();
  });

  // --- Negative controls: must NOT be flagged ---
  test('clean test with legitimate waits', async ({ page }) => {
    await page.goto('https://example.com');
    await page.waitForURL('https://example.com/dashboard');   // CLEAN: waitForURL is a real API
    await page.waitForLoadState('networkidle');               // CLEAN: legitimate Playwright wait
    await expect(page.locator('#title')).toBeVisible();        // CLEAN: assertion, not a wait
    await expect(page.locator('#title')).toContainText('Hi');  // CLEAN: assertion, not a wait
  });

  test('clean test using setTimeout for abort, not sleep', async ({ page }) => {
    const controller = new AbortController();
    setTimeout(() => controller.abort(), 5000);   // CLEAN: abort controller, not a sleep
    await page.goto('https://example.com', { signal: controller.signal });
    await expect(page.locator('#ok')).toBeVisible();
  });

  // --- Edge case: sleep with a NON-numeric argument ---
  test('sleep with a variable argument', async ({ page }) => {
    const duration = 1000;
    await page.goto('https://example.com');
    await sleep(duration);                  // CLEAN: sleep(variable) is intentionally NOT matched
    await expect(page.locator('#ok')).toBeVisible();
  });

});