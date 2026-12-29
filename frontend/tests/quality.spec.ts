import { test, expect } from '@playwright/test';
import { enterDemoWorkspace } from './helpers';

test('creates a rule, runs validation, inspects failures, and exports', async ({ page }) => {
  await enterDemoWorkspace(page);
  await page.goto('/datasets');
  await page.getByLabel('Choose dataset file').setInputFiles('tests/fixtures/sample.csv');
  await page.getByRole('button', { name: 'Import dataset' }).click();
  await page.waitForURL(/\/datasets\/[^/]+$/);

  await page.getByRole('link', { name: 'Data quality' }).click();
  await page.waitForURL(/\/quality$/);
  await expect(page.getByRole('heading', { name: 'Validation rules', level: 1 })).toBeVisible();

  await page.getByRole('button', { name: 'New rule' }).click();
  const form = page.locator('.rule-form');
  await form.getByLabel('Rule name').fill('Score is integer');
  await form.locator('select').nth(0).selectOption({ label: 'score' });
  await form.locator('select').nth(1).selectOption({ label: 'Data type' });
  await form.locator('select').nth(2).selectOption({ label: 'Integer' });
  await page.getByRole('button', { name: 'Create rule' }).click();

  await expect(page.getByText('Score is integer', { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'Run validation' }).click();
  await expect(page.getByText('Validation failures', { exact: true })).toBeVisible();
  await expect(page.getByText('not a valid integer').first()).toBeVisible();
  await expect(page.getByText('95.5', { exact: true })).toBeVisible();

  const exportLink = page.getByRole('link', { name: 'Export CSV' });
  await expect(exportLink).toBeVisible();
  await expect(exportLink).toHaveAttribute('href', /\/validations\/.+\/export$/);

  const kindFilter = page.locator('.filters-row select').nth(2);
  await kindFilter.selectOption({ label: 'Missing' });
  await expect(page.getByText('No matching failures')).toBeVisible();
  await kindFilter.selectOption({ label: 'All kinds' });
  await expect(page.getByText('not a valid integer').first()).toBeVisible();

  // Clean up: return to the profile and delete the dataset.
  await page.getByRole('link', { name: /← sample\.csv/ }).click();
  await expect(page).toHaveURL(/\/datasets\/[^/]+$/);
  page.once('dialog', (dialog) => void dialog.accept());
  await page.getByRole('button', { name: 'Delete dataset' }).click();
  await expect(page).toHaveURL(/\/datasets$/);
});
