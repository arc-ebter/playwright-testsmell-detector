const { test, expect } = require('@playwright/test');

// Sleepy Test smell fixture file
// Covers all 3 patterns in SleepyTestDetector:
//   1. page.waitForTimeout()    hard-coded time wait
//   2. page.pause()             debug artifact / blocks CI
//   3. sleep(n)                 generic sleep function

test.describe('Sleepy tests', () => {

  // Covers: waitForTimeout (x2), pause
  test('should use waitForTimeout and pause (bad smell)', async ({ page }) => {
    await page.goto('https://example.com');
    await page.waitForTimeout(2000);                                              // SMELL: waitForTimeout
    await page.click('button');
    await page.waitForTimeout(3000);                                              // SMELL: waitForTimeout
    await page.pause();                                                           // SMELL: pause

    expect(await page.locator('#result').textContent()).toContain('Done');
  });

  // Covers: sleep(n)
  test('should use sleep function (bad smell)', async ({ page }) => {
    await page.goto('https://example.com');
    await sleep(2000);                                                            // SMELL: sleep(n)
    await page.click('button');
    await sleep(1000);                                                            // SMELL: sleep(n)

    expect(await page.locator('#result').textContent()).toContain('Done');
  });

  // Covers: waitForTimeout with variable (still a smell)
  test('should use waitForTimeout with variable (bad smell)', async ({ page }) => {
    const TIMEOUT = 5000;
    await page.goto('https://example.com');
    await page.waitForTimeout(TIMEOUT);                                           // SMELL: waitForTimeout

    expect(await page.locator('h1')).toBeTruthy();
  });

  // NOT a smell — setTimeout used as abort controller (no Promise wrap, no await)
  test('clean: setTimeout used as abort controller', async ({ page }) => {
    const controller = new AbortController();
    setTimeout(() => controller.abort(), 30000);                                  // NOT a smell — bare setTimeout, no await
    await page.goto('https://example.com');
    await expect(page.locator('h1')).toContainText('Example Domain');
  });

  // NOT a smell — correct Playwright patterns (negative control)
  test('clean comparison: no sleeps', async ({ page }) => {
    await page.goto('https://example.com');
    await expect(page.locator('h1')).toContainText('Example Domain');            // auto-waiting assertion
    await page.waitForURL('https://example.com/');                               // legitimate URL wait
    await expect(page.locator('h1')).toBeVisible();                              // visibility assertion
  });

});