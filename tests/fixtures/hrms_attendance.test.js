// @ts-check
const { test } = require('@playwright/test');

let webContext;
test.beforeAll(async ({ browser }) => {
  const context = await browser.newContext();
  
  const page = await context.newPage();
  const pageURL = 'https://hrms.exeterpremedia.com/exeterpremedia/zp#attendance/entry/calendarview';
  await page.goto(pageURL);
  await page.type('#login_id', 'abishek.v@exeterpremedia.com');
  await page.click('#nextbtn');
  await page.type('#password', 'Ab!shek7');
  await page.click('#nextbtn');
  await page.waitForTimeout(3000);
  
  await context.storageState({path: 'hrms.json'});
  webContext = await browser.newContext({storageState: 'hrms.json'});
  await context.close();
});

test('attendance calender view', async () => {
  const page = await webContext.newPage();
  await page.waitForTimeout(3000);
  await page.goto('https://hrms.exeterpremedia.com/exeterpremedia/zp#attendance/entry/calendarview');
  await page.pause();
});

test('Leave status', async () => {
  const page = await webContext.newPage();
  await page.waitForTimeout(3000);
  await page.goto('https://hrms.exeterpremedia.com/exeterpremedia/zp#leavetracker/views/list');
  await page.pause();
});

test('Exeter Bridge', async () => {
  const page = await webContext.newPage();
  await page.waitForTimeout(3000);
  await page.goto('https://bridge.exeterpremedia.com/home');
  await page.pause();
});