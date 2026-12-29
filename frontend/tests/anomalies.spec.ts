import { test, expect } from '@playwright/test';
import { enterDemoWorkspace } from './helpers';

test('configures detectors, runs detection, inspects anomalies, and exports', async ({ page }) => {
  await enterDemoWorkspace(page);
  await page.goto('/datasets');
  await page.getByLabel('Choose dataset file').setInputFiles('tests/fixtures/anomalies.csv');
  await page.getByRole('button', { name: 'Import dataset' }).click();
  await page.waitForURL(/\/datasets\/[^/]+$/);

  await page.getByRole('link', { name: 'Anomalies' }).first().click();
  await page.waitForURL(/\/anomalies$/);
  await expect(page.getByRole('heading', { name: 'Statistical anomalies', level: 1 })).toBeVisible();

  // Add an IQR detector on the numeric column.
  await page.getByRole('button', { name: 'New detection' }).click();
  const form = page.locator('.rule-form');
  await form.locator('select').nth(0).selectOption({ label: 'amount (integer)' });
  await form.locator('select').nth(1).selectOption({ label: 'IQR outlier' });
  const firstSave = page.waitForResponse(
    (resp) => resp.url().includes('/anomaly-configs') && resp.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Add detection' }).click();
  await firstSave;
  await expect(page.getByText('IQR outlier', { exact: true })).toBeVisible();

  // Add a date bound detector.
  await page.getByRole('button', { name: 'New detection' }).click();
  const form2 = page.locator('.rule-form');
  await form2.locator('select').nth(0).selectOption({ label: 'when (date)' });
  await form2.locator('select').nth(1).selectOption({ label: 'Date anomaly' });
  await form2.locator('input[type="date"]').nth(0).fill('2020-01-01');
  const secondSave = page.waitForResponse(
    (resp) => resp.url().includes('/anomaly-configs') && resp.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Add detection' }).click();
  await secondSave;
  await expect(page.locator('.count-pill').first()).toHaveText('2');

  await page.getByRole('button', { name: 'Run detection' }).click();
  await expect(page.getByText('Anomalies found', { exact: true })).toBeVisible();
  await expect(page.getByText('500', { exact: true }).first()).toBeVisible();
  await expect(page.getByText('1990-05-05', { exact: true }).first()).toBeVisible();
  await expect(page.getByText(/IQR boundary/).first()).toBeVisible();

  const exportLink = page.getByRole('link', { name: 'Export CSV' });
  await expect(exportLink).toBeVisible();
  await expect(exportLink).toHaveAttribute('href', /\/anomaly-runs\/.+\/export$/);

  // Filter by method.
  const methodFilter = page.locator('.filters-row select').nth(1);
  await methodFilter.selectOption({ label: 'Date anomaly' });
  await page.getByRole('button', { name: 'Apply' }).click();
  await expect(page.getByText('1990-05-05', { exact: true }).first()).toBeVisible();
  await expect(page.getByText('500', { exact: true })).toHaveCount(0);

  // Clean up.
  await page.getByRole('link', { name: /← anomalies\.csv/ }).click();
  await expect(page).toHaveURL(/\/datasets\/[^/]+$/);
  page.once('dialog', (dialog) => void dialog.accept());
  await page.getByRole('button', { name: 'Delete dataset' }).click();
  await expect(page).toHaveURL(/\/datasets$/);
});
