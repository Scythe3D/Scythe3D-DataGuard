import { test, expect } from '@playwright/test';
import { enterDemoWorkspace } from './helpers';

test('application shell loads and connects to backend', async ({ page }) => {
  await enterDemoWorkspace(page);
  await expect(page.getByRole('heading', { name: 'Import data. Understand it clearly.' })).toBeVisible();
  await expect(page.getByText('Backend connected', { exact: true })).toBeVisible();
  await expect(page.getByText('Database: sqlite', { exact: true })).toBeVisible();
});
