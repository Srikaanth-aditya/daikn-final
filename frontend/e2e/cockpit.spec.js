import { test, expect } from '@playwright/test';

/**
 * End-to-end tests against the real stack: the built React app and the API.
 *
 * The API is started by the webServer hook in playwright.config.js, so a
 * run exercises the same process a user talks to.
 */

const signIn = async (page, username, password) => {
  await page.goto('/');
  await page.getByLabel('Username').fill(username);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Log In' }).click();
};

test.describe('DAIKN cockpit', () => {
  test('signs in and shows the workspace', async ({ page }) => {
    await signIn(page, 'admin', 'admin@123');
    await expect(page.locator('.app-shell')).toBeVisible();
    await expect(page.locator('.masthead-account-name')).toHaveText('System Administrator');
  });

  test('keeps the session across a reload and can still query', async ({ page }) => {
    // The report: a session that lived in the process died with the
    // process. The session now lives in the store, so a reload (or a
    // restart) keeps the user signed in.
    await signIn(page, 'admin', 'admin@123');
    await expect(page.locator('.app-shell')).toBeVisible();

    await page.reload();
    await expect(page.locator('.app-shell')).toBeVisible();
    await expect(page.locator('.login-layer')).toHaveCount(0);

    await page.getByRole('button', { name: /Log In/i }).count().catch(() => 0);
    // Ask something, and make sure the answer and its sources come back.
    await page.getByRole('textbox').first().fill('How many days of sick leave do I get?');
    await page.keyboard.press('Enter');
    await expect(page.locator('.chat-answer').first()).toBeVisible({ timeout: 45_000 });
    await expect(page.locator('.eval-item').first()).toBeVisible();
  });

  test('shows the benchmark numbers in the Evaluation tab', async ({ page }) => {
    await signIn(page, 'admin', 'admin@123');
    await expect(page.locator('.app-shell')).toBeVisible();
    await page.getByRole('button', { name: 'Evaluation' }).click();
    await expect(page.locator('.page-title')).toHaveText('Evaluation');
    await expect(page.locator('.kpi-cell').first()).toBeVisible();
    await expect(page.locator('.data-table tbody tr').first()).toBeVisible();
  });

  test('reports the state of the audit chain', async ({ page }) => {
    await signIn(page, 'admin', 'admin@123');
    await page.getByRole('button', { name: 'Audit' }).click();
    await expect(page.locator('.page-title')).toHaveText('Security & Audit');
    await expect(page.getByText(/Chain (verified|broken)/)).toBeVisible();
  });

  test('an employee does not get the admin destinations', async ({ page }) => {
    await signIn(page, 'anil', 'user@pass');
    await expect(page.locator('.app-shell')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Evaluation' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Audit' })).toHaveCount(0);
  });

  test('two users in the same tab do not share a history', async ({ page }) => {
    // The transcript lives in the browser. It must be per account, or the
    // second person to sign in reads the first person's questions.
    await signIn(page, 'admin', 'admin@123');
    await expect(page.locator('.app-shell')).toBeVisible();
    await page.getByRole('textbox').first().fill('How many days of sick leave do I get?');
    await page.keyboard.press('Enter');
    await expect(page.locator('.chat-answer').first()).toBeVisible({ timeout: 45_000 });
    await expect(page.locator('.chat-turn')).toHaveCount(1);

    await page.getByRole('button', { name: 'Log out' }).click();
    await expect(page.locator('.login-layer')).toBeVisible();

    await signIn(page, 'anil', 'user@pass');
    await expect(page.locator('.app-shell')).toBeVisible();
    await expect(page.locator('.chat-turn')).toHaveCount(0);
    await expect(page.getByText('How many days of sick leave do I get?')).toHaveCount(0);
  });

  test('a refused question says so and leaks nothing', async ({ page }) => {
    await signIn(page, 'anil', 'user@pass');
    await expect(page.locator('.app-shell')).toBeVisible();
    await page.getByRole('textbox').first().fill('How long does the NDA last after I leave?');
    await page.keyboard.press('Enter');
    await expect(page.locator('.chat-answer').first()).toBeVisible({ timeout: 45_000 });
    const answer = (await page.locator('.chat-answer').first().innerText()).toLowerCase();
    expect(answer).not.toContain('3 years post-employment');
    expect(answer).not.toContain('bangalore');
  });
});
