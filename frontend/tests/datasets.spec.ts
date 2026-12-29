import { test, expect } from '@playwright/test';
import { enterDemoWorkspace } from './helpers';

test('uploads a CSV dataset and renders its profile', async ({ page }) => {
  await enterDemoWorkspace(page);
  await page.goto('/datasets');
  await expect(page.getByRole('heading', { name: 'Datasets', exact: true })).toBeVisible();

  await page.getByLabel('Choose dataset file').setInputFiles('tests/fixtures/sample.csv');
  await expect(page.locator('.dropzone-copy strong')).toHaveText('sample.csv');
  await page.getByRole('button', { name: 'Import dataset' }).click();

  await page.waitForURL(/\/datasets\/[^/]+$/);
  await expect(page.getByRole('heading', { name: 'sample.csv' })).toBeVisible();
  await expect(page.getByText('Completeness', { exact: true })).toBeVisible();
  const scoreColumnButton = page.locator('.data-table').getByRole('button', { name: 'score' });
  await expect(scoreColumnButton).toBeVisible();

  await scoreColumnButton.click();
  await expect(page.getByText('Numeric profile')).toBeVisible();
  await expect(page.getByText('Minimum', { exact: true })).toBeVisible();

  // Unified overview: analysis activity and report download are present.
  await expect(page.getByRole('heading', { name: 'Recent runs' })).toBeVisible();
  const reportLink = page.getByRole('link', { name: 'Download report' });
  await expect(reportLink).toBeVisible();
  await expect(reportLink).toHaveAttribute('href', /\/api\/datasets\/[^/]+\/report$/);

  page.once('dialog', (dialog) => void dialog.accept());
  await page.getByRole('button', { name: 'Delete dataset' }).click();
  await expect(page).toHaveURL(/\/datasets$/);
});
