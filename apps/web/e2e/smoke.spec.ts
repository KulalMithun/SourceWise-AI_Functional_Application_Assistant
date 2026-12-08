import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const WCAG_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

async function expectZeroAxeViolations(page: Page) {
  await page.evaluate(async () => {
    const anims = document
      .getAnimations()
      .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity);
    await Promise.all(anims.map((a) => a.finished.catch(() => {})));
  });
  const results = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
  expect(results.violations).toEqual([]);
}

async function expectNoHorizontalScroll(page: Page) {
  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(metrics.scrollWidth).toBeLessThanOrEqual(metrics.innerWidth);
}

test.describe("SourceWise Responsive, Touch & Accessibility Suite", () => {
  test("design system passes WCAG 2.2 AA and zero horizontal overflow across devices", async ({
    page,
  }) => {
    await page.goto("/design-system");
    await expect(page.getByRole("heading", { name: "SourceWise Design System" })).toBeVisible();
    await expect(page.getByRole("link", { name: /Back to/ })).toBeVisible();
    await page.getByRole("button", { name: "Simulate Save" }).click();
    await expect(page.getByText("Save simulation finished.")).toBeVisible({ timeout: 5000 });
    await expectNoHorizontalScroll(page);
    await expectZeroAxeViolations(page);

    await page.getByRole("button", { name: /Theme:/ }).click();
    await expect(page.locator("html")).toHaveClass(/dark/);
    await page.waitForTimeout(200);
    await expectNoHorizontalScroll(page);
    await expectZeroAxeViolations(page);
  });

  test("login route passes WCAG 2.2 AA, layout snapshots at 390/768/1440, and keyboard shrink checks", async ({
    page,
    browserName,
  }, testInfo) => {
    await page.goto("/login");
    await expect(page.getByRole("heading", { name: "Sign in to SourceWise" })).toBeVisible();
    await expectNoHorizontalScroll(page);
    await expectZeroAxeViolations(page);

    // Screenshot assertion at the project's viewport or explicit widths on desktop Chrome
    if (testInfo.project.name === "desktop-chrome") {
      for (const width of [390, 768, 1440]) {
        await page.setViewportSize({ width, height: 844 });
        await expectNoHorizontalScroll(page);
        await expect(page).toHaveScreenshot(`login-${width}-${browserName}.png`, {
          animations: "disabled",
        });
      }
      await page.setViewportSize({ width: 1440, height: 900 });
    } else {
      await expectNoHorizontalScroll(page);
    }

    // Touch tap or click validation check plus reduced viewport height simulating soft keyboard
    const signInBtn = page.getByRole("button", { name: "Sign in" });
    const box = await signInBtn.boundingBox();
    expect(box?.height).toBeGreaterThanOrEqual(36);

    const passwordInput = page.getByLabel("Password");
    await passwordInput.focus();
    await page.setViewportSize({ width: 390, height: 420 });
    await passwordInput.evaluate((el) => el.scrollIntoView({ block: "nearest" }));
    const inputBox = await passwordInput.boundingBox();
    expect(inputBox).not.toBeNull();
    if (inputBox) {
      expect(inputBox.y + inputBox.height).toBeLessThanOrEqual(420);
    }

    await signInBtn.click();
    await expect(
      page.getByRole("alert").filter({ hasText: "Enter both your email address and password." })
    ).toBeVisible();
  });

  test("touch interaction and mobile drawer checks on touch devices", async ({
    page,
  }, testInfo) => {
    test.skip(!testInfo.project.use.hasTouch, "Runs on touch-enabled mobile/tablet projects");
    await page.goto("/design-system");
    const themeBtn = page.getByRole("button", { name: /Theme:/ });
    const btnBox = await themeBtn.boundingBox();
    expect(btnBox?.height).toBeGreaterThanOrEqual(44);
    await themeBtn.tap();
    await expect(page.locator("html")).toHaveClass(/dark/);
  });

  test("reduced motion disables animated durations while preserving visibility", async ({
    page,
  }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/design-system");
    const duration = await page.evaluate(() => {
      const el = document.querySelector(".sw-shimmer");
      return el ? getComputedStyle(el).animationDuration : "0s";
    });
    expect(parseFloat(duration)).toBeLessThanOrEqual(0.01);
  });

  test("forgot and reset password pages pass accessibility, overflow, and token strip checks", async ({
    page,
  }) => {
    await page.goto("/login");
    await expect(page.getByRole("link", { name: "Forgot password?" })).toBeVisible();
    await page.getByRole("link", { name: "Forgot password?" }).click();
    await expect(page).toHaveURL(/\/forgot-password/);
    await expectNoHorizontalScroll(page);
    await expectZeroAxeViolations(page);

    await page.goto("/reset-password?token=invalid_test_token_value_123456");
    await expect(page).toHaveURL(/\/reset-password$/);
    await expect(page.getByRole("heading", { name: "Choose a new password" })).toBeVisible();
    await expectNoHorizontalScroll(page);
    await expectZeroAxeViolations(page);
  });

  test("full PM/Admin workflow, mobile sheet, and soft-keyboard chat overlap check", async ({
    page,
  }, testInfo) => {
    test.skip(!process.env.RUN_LIVE_E2E, "Set RUN_LIVE_E2E=1 when API+Postgres+Redis are running");

    await page.goto("/login");
    await page.getByLabel("Work email").fill("admin@sourcewise.dev");
    await page.getByLabel("Password").fill("AdminPassw0rd!");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/projects/);
    await expectNoHorizontalScroll(page);
    await expectZeroAxeViolations(page);

    await page.getByRole("button", { name: "Connect repository" }).click();
    await page.getByLabel("Project display name").fill("E2E ERP");
    await page.getByLabel("HTTPS Repository URL").fill("fixture://erp_sample");
    await page.getByRole("button", { name: "Validate connection" }).click();
    await expect(page.getByText(/Read access verified/)).toBeVisible();
    await page.getByRole("button", { name: "Connect & Start Ingestion" }).click();

    await expect(page).toHaveURL(/\/ingestion/);
    await expect(page.getByText("8/8 stages (100%)")).toBeVisible({ timeout: 30000 });
    await expectNoHorizontalScroll(page);

    if (testInfo.project.name === "desktop-chrome") {
      await page.getByRole("link", { name: "Functional Brief" }).click();
      await expect(page.getByText(/Technical snapshot/)).toBeVisible();
      await expectNoHorizontalScroll(page);
      await expectZeroAxeViolations(page);

      await page.getByRole("link", { name: "Functional Q&A" }).click();
      const chatInput = page.getByPlaceholder(
        "Ask about a workflow, rule, permission, or support issue..."
      );
      await chatInput.fill("Can we allow partial shipment of a sales order?");
      await page.getByRole("button", { name: "Ask" }).click();
      await expect(page.getByText("Verified evidence")).toBeVisible({ timeout: 20000 });
      await expectNoHorizontalScroll(page);
      await expectZeroAxeViolations(page);

      // Simulate phone viewport + soft keyboard height shrink on chat input
      await page.setViewportSize({ width: 390, height: 420 });
      await chatInput.focus();
      const qaBox = await chatInput.boundingBox();
      expect(qaBox).not.toBeNull();
      if (qaBox) {
        expect(qaBox.y + qaBox.height).toBeLessThanOrEqual(420);
      }
      await page.setViewportSize({ width: 1440, height: 900 });

      await page.getByRole("link", { name: "Impact Analysis" }).click();
      await page
        .getByLabel("Proposed enhancement in plain language")
        .fill("Allow multiple approval levels on purchase orders");
      await page.getByRole("button", { name: "Analyze Impact" }).click();
      await expect(page.getByText(/Indicative Complexity:/)).toBeVisible({ timeout: 20000 });
      await expect(page.getByText("Impact Flow Diagram")).toBeVisible();
      await expectNoHorizontalScroll(page);
      await expectZeroAxeViolations(page);

      await page.getByRole("link", { name: "Documents" }).click();
      await page.getByRole("button", { name: "Generate Documentation" }).click();
      await expect(page.getByRole("link", { name: "DOCX" }).first()).toBeVisible({
        timeout: 20000,
      });
      await expect(page.getByRole("link", { name: "PDF" }).first()).toBeVisible();
      await expectNoHorizontalScroll(page);
      await expectZeroAxeViolations(page);

      // Verify Settings shows profile details and stats
      await page.getByRole("link", { name: "Settings" }).click();
      await expect(page.getByRole("heading", { name: "Profile, Stats & Security" })).toBeVisible();
      await expect(page.getByText("Ready Briefs")).toBeVisible();
      await expectNoHorizontalScroll(page);
      await expectZeroAxeViolations(page);

      // Verify curved project switcher popup & delete E2E ERP completely
      const switcherBtn = page.getByRole("button", { name: /Switch project/ });
      await switcherBtn.click();
      await expect(page.getByRole("listbox", { name: "Available projects" })).toBeVisible();
      await page.keyboard.press("Escape");

      await page.getByRole("link", { name: "Projects" }).click();
      const deleteButtons = page.getByRole("button", { name: "Delete E2E ERP" });
      await expect(deleteButtons.first()).toBeVisible({ timeout: 10000 });
      const beforeCount = await deleteButtons.count();
      expect(beforeCount).toBeGreaterThanOrEqual(1);
      await deleteButtons.first().click();
      await page.getByRole("button", { name: "Confirm" }).click();
      await expect(deleteButtons).toHaveCount(beforeCount - 1);
    }

    if (testInfo.project.name === "desktop-chrome") {
      // Live email recovery loop via Mailpit API when Compose stack is running
      const mailpitUrl = process.env.MAILPIT_API_URL || "http://localhost:8025";
      const adminResetEmail = `e2e-recovery-${Date.now()}@sourcewise.dev`;
      await page.goto("/admin");
      await page.getByLabel("New user email").fill(adminResetEmail);
      await page.getByLabel("New user full name").fill("E2E Recovery");
      await page.getByLabel("New user password").fill("InitialE2ePass1!");
      await page.getByRole("button", { name: "Create User" }).click();
      await expect(page.getByText(adminResetEmail).last()).toBeVisible({ timeout: 10000 });

      await page.goto("/forgot-password");
      await page.getByLabel("Work email").fill(adminResetEmail);
      await page.getByRole("button", { name: "Send reset link" }).click();
      await expect(
        page.getByText(
          "If an account exists for that email address, we have sent a password reset link."
        )
      ).toBeVisible();

      const msgResp = await page.request.get(`${mailpitUrl}/api/v1/messages?limit=5`);
      expect(msgResp.ok()).toBe(true);
      const msgJson = (await msgResp.json()) as {
        messages: Array<{ ID: string; To: Array<{ Address: string }> }>;
      };
      const match = msgJson.messages.find((m) =>
        m.To.some((to) => to.Address.toLowerCase() === adminResetEmail)
      );
      expect(match).toBeDefined();
      if (match) {
        const detailResp = await page.request.get(`${mailpitUrl}/api/v1/message/${match.ID}`);
        const detail = (await detailResp.json()) as { Text: string };
        const tokenMatch = detail.Text.match(/\/reset-password\?token=([A-Za-z0-9\-_]+)/);
        expect(tokenMatch).not.toBeNull();
        if (tokenMatch) {
          await page.goto(`/reset-password?token=${tokenMatch[1]}`);
          await page.getByLabel("New password", { exact: true }).fill("RecoveredPass1!");
          await page.getByLabel("Confirm new password").fill("RecoveredPass1!");
          await page.getByRole("button", { name: "Update password" }).click();
          await expect(page).toHaveURL(/\/login\?reset=success/);

          await page.getByLabel("Work email").fill(adminResetEmail);
          await page.getByLabel("Password").fill("RecoveredPass1!");
          await page.getByRole("button", { name: "Sign in" }).click();
          await expect(page).toHaveURL(/\/projects/);
        }
      }
    }
  });
});
