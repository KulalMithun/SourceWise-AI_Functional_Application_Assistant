import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test.describe("SourceWise End-to-End Smoke & Accessibility", () => {
  test("design system route passes axe WCAG 2.2 AA accessibility check", async ({ page }) => {
    await page.goto("/design-system");
    await expect(page.getByRole("heading", { name: "SourceWise Design System" })).toBeVisible();
    const results = await new AxeBuilder({ page }).analyze();
    expect(results.violations).toEqual([]);
  });

  test("full PM/Admin workflow when live stack is running", async ({ page }) => {
    test.skip(!process.env.RUN_LIVE_E2E, "Set RUN_LIVE_E2E=1 when API+Postgres+Redis are running");

    // 1. Login as Admin
    await page.goto("/login");
    await page.getByLabel("Work email").fill("admin@sourcewise.dev");
    await page.getByLabel("Password").fill("AdminPassw0rd!");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/projects/);

    // 2. Connect fixture repository
    await page.getByRole("button", { name: "Connect repository" }).click();
    await page.getByLabel("Project display name").fill("E2E ERP");
    await page.getByLabel("HTTPS Repository URL").fill("fixture://erp_sample");
    await page.getByRole("button", { name: "Validate connection" }).click();
    await expect(page.getByText(/Read access verified/)).toBeVisible();
    await page.getByRole("button", { name: "Connect & Start Ingestion" }).click();

    // 3. Watch ingestion complete
    await expect(page).toHaveURL(/\/ingestion/);
    await expect(page.getByText("completed").first()).toBeVisible({ timeout: 30000 });

    // 4. Open brief, ask Q&A, open evidence
    await page.getByRole("link", { name: "Functional Brief" }).click();
    await expect(page.getByText(/Technical snapshot/)).toBeVisible();

    await page.getByRole("link", { name: "Functional Q&A" }).click();
    await page
      .getByPlaceholder("Ask about a workflow, rule, permission, or support issue...")
      .fill("Can we allow partial shipment of a sales order?");
    await page.getByRole("button", { name: "Ask" }).click();
    await expect(page.getByText("Verified evidence")).toBeVisible({ timeout: 20000 });

    // 5. Impact analysis
    await page.getByRole("link", { name: "Impact Analysis" }).click();
    await page
      .getByLabel("Proposed enhancement in plain language")
      .fill("Allow multiple approval levels on purchase orders");
    await page.getByRole("button", { name: "Analyze Impact" }).click();
    await expect(page.getByText(/Indicative Complexity:/)).toBeVisible({ timeout: 20000 });

    // 6. Generate DOCX/PDF docs
    await page.getByRole("link", { name: "Documents" }).click();
    await page.getByRole("button", { name: "Generate Documentation" }).click();
    await expect(page.getByRole("link", { name: "DOCX" }).first()).toBeVisible({ timeout: 20000 });
    await expect(page.getByRole("link", { name: "PDF" }).first()).toBeVisible();
  });
});
