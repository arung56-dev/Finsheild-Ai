import { expect, test } from "@playwright/test";

test("smoke: login -> dashboard -> alert queue", async ({ page }) => {
  await page.goto("/login");

  await expect(page.getByLabel(/Username/i)).toHaveValue("");
  await expect(page.getByLabel(/Password/i)).toHaveValue("");

  await page.getByLabel(/Username/i).fill("admin");
  await page.getByLabel(/Password/i).fill("Admin@FinShield2026");
  await page.getByRole("button", { name: /Sign In/i }).click();

  await expect(page).toHaveURL(/\/app\/overview/);
  await expect(page.getByText(/Total Transactions/i).first()).toBeVisible();

  await page
    .getByRole("navigation", { name: /Primary navigation/i })
    .getByRole("link", { name: /Alert Queue/i })
    .click();

  await expect(page).toHaveURL(/\/app\/alerts/);
  await expect(page.getByRole("heading", { name: /Fraud Triage & SLA Alert Queue/i })).toBeVisible();
  await expect(page.getByRole("table", { name: /Fraud alert triage queue/i })).toBeVisible();
});
