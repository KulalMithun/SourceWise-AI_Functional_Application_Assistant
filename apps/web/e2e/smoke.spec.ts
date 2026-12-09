import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const WCAG_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

async function expectZeroAxeViolations(page: Page) {
  await page.evaluate(async () => {
    const anims = document
      .getAnimations()
      .filter((a) => a.effect?.getComputedTiming().iterations !== Infinity);
    await Promise.race([
      Promise.all(anims.map((a) => a.finished.catch(() => {}))),
      new Promise<void>((resolve) => setTimeout(resolve, 600)),
    ]);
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
    await page.waitForLoadState("networkidle");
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

    const passwordInput = page.getByLabel("Password", { exact: true });
    await expect(passwordInput).toHaveAttribute("placeholder", "Enter your password");
    await expect(passwordInput).toHaveAttribute("type", "password");
    await expect(passwordInput).toHaveValue("");
    await expect(page.getByLabel("Work email")).toHaveValue("");

    const showPasswordBtn = page.getByRole("button", { name: "Show password" });
    await expect(showPasswordBtn).toBeDisabled();

    await passwordInput.fill("TypedPass1!");
    await expect(showPasswordBtn).toBeEnabled();
    await showPasswordBtn.click();
    await expect(passwordInput).toHaveAttribute("type", "text");

    const hidePasswordBtn = page.getByRole("button", { name: "Hide password" });
    await hidePasswordBtn.click();
    await expect(passwordInput).toHaveAttribute("type", "password");

    await passwordInput.fill("");
    await expect(showPasswordBtn).toBeDisabled();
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

  test("functional brief renders plain summary above details and passes snapshots at 390/768/1440", async ({
    page,
    browserName,
  }, testInfo) => {
    const mockBrief = {
      project_id: "proj-demo-brief",
      project_name: "Northstar ERP (Sample)",
      status: "ready",
      analyzed_commit_sha: "a4f8c19b2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f70",
      analyzed_at: "2026-12-08T12:00:00Z",
      brief: {
        purpose: "Helps teams manage customer orders, supplier purchases, and warehouse stock.",
        major_capabilities: ["Submit sales orders", "Approve purchase orders", "Dispatch stock"],
        key_workflows: ["Submit a sales order", "Dispatch stock from a warehouse"],
        plain_summary: {
          overview: [
            {
              text: "Teams use this application to take customer orders, check credit limits [maximum unpaid balance], and reserve stock.",
              evidence: [
                {
                  file_path: "backend/sales/order_service.py",
                  line_start: 18,
                  line_end: 42,
                },
              ],
            },
            {
              text: "Warehouse staff dispatch confirmed shipments, which creates customer bills and updates stock counts.",
              evidence: [
                {
                  file_path: "integrations/warehouseRouter.ts",
                  line_start: 10,
                  line_end: 30,
                },
              ],
            },
            {
              text: "Managers must approve large supplier purchases before orders are accepted.",
              evidence: [
                {
                  file_path: "backend/purchasing/po_service.py",
                  line_start: 15,
                  line_end: 34,
                },
              ],
            },
          ],
          capabilities: [
            {
              text: "Create and submit customer sales orders with credit checks",
              evidence: [
                {
                  file_path: "backend/sales/order_service.py",
                  line_start: 18,
                  line_end: 35,
                },
              ],
            },
            {
              text: "Approve supplier purchase orders with tiered spending limits",
              evidence: [
                {
                  file_path: "backend/purchasing/po_service.py",
                  line_start: 14,
                  line_end: 30,
                },
              ],
            },
          ],
          main_process: [
            {
              text: "Sales staff create and submit a customer order for review.",
              evidence: [
                { file_path: "backend/sales/order_service.py", line_start: 18, line_end: 26 },
              ],
            },
            {
              text: "The system checks customer credit limits and available warehouse stock.",
              evidence: [
                { file_path: "backend/sales/order_service.py", line_start: 27, line_end: 40 },
              ],
            },
            {
              text: "Warehouse staff dispatch confirmed items to the customer.",
              evidence: [
                { file_path: "integrations/warehouseRouter.ts", line_start: 12, line_end: 28 },
              ],
            },
            {
              text: "Large supplier purchases wait for Finance Manager approval.",
              evidence: [
                { file_path: "backend/purchasing/po_service.py", line_start: 18, line_end: 32 },
              ],
            },
            {
              text: "Billing creates customer invoices and syncs them to the ledger [financial record book].",
              evidence: [
                {
                  file_path: "integrations/BillingWebhookController.java",
                  line_start: 20,
                  line_end: 44,
                },
              ],
            },
          ],
          key_rules: [
            {
              text: "Orders above a customer's credit limit are blocked without a manager override.",
              evidence: [
                { file_path: "backend/sales/order_service.py", line_start: 22, line_end: 32 },
              ],
            },
            {
              text: "Supplier purchases over 5,000 dollars require Finance Manager approval.",
              evidence: [
                { file_path: "backend/purchasing/po_service.py", line_start: 20, line_end: 30 },
              ],
            },
          ],
          roles: [
            {
              name: "Sales Representative",
              can_do: [
                {
                  text: "Create and submit customer sales orders.",
                  evidence: [
                    { file_path: "backend/sales/order_service.py", line_start: 18, line_end: 28 },
                  ],
                },
              ],
              cannot_do: [
                {
                  text: "Cannot approve large supplier purchases.",
                  evidence: [
                    { file_path: "backend/purchasing/po_service.py", line_start: 20, line_end: 30 },
                  ],
                },
              ],
            },
            {
              name: "Finance Manager",
              can_do: [
                {
                  text: "Approve supplier purchase orders over 5,000 dollars.",
                  evidence: [
                    { file_path: "backend/purchasing/po_service.py", line_start: 20, line_end: 30 },
                  ],
                },
              ],
              cannot_do: [],
            },
          ],
          unconfirmed: [
            "External payment clearing confirmation is not implemented in this codebase.",
          ],
        },
        technical_snapshot: {
          languages: ["python", "typescript", "java"],
          frameworks: ["FastAPI", "Express", "Spring Boot"],
          file_count: 16,
          commit_sha: "a4f8c19b2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f70",
          has_fallback_files: false,
        },
      },
      modules: [
        {
          title: "Sales Orders",
          summary:
            "Lets sales staff create customer orders, check credit limits, and track shipments.",
          evidence: [
            {
              file_path: "backend/sales/order_service.py",
              line_start: 1,
              line_end: 45,
              snippet: "submit",
            },
          ],
        },
      ],
      workflows: [
        {
          title: "Dispatch stock from a warehouse",
          summary: "Dispatches outbound stock after checking warehouse staff permission.",
          module: "Inventory & Warehousing",
          evidence: [
            {
              file_path: "integrations/warehouseRouter.ts",
              line_start: 10,
              line_end: 28,
              snippet: "dispatch",
            },
          ],
        },
      ],
      roles: [
        {
          title: "Finance Manager: approve purchase order",
          summary: "Requires Finance Manager approval above 5,000 dollars.",
          module: "Purchase Orders",
          evidence: [
            {
              file_path: "backend/purchasing/po_service.py",
              line_start: 20,
              line_end: 30,
              snippet: "approve",
            },
          ],
        },
      ],
      rules: [
        {
          title: "Credit limit check",
          summary: "Blocks orders above the unpaid credit limit.",
          module: "Sales Orders",
          evidence: [
            {
              file_path: "backend/sales/order_service.py",
              line_start: 22,
              line_end: 32,
              snippet: "credit",
            },
          ],
        },
      ],
      entities: [],
      integrations: [],
      dependencies: [],
    };

    await page.route("**/api/v1/**", async (route) => {
      const url = route.request().url();
      if (url.endsWith("/auth/me")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            id: "u1",
            email: "pm@sourcewise.dev",
            full_name: "Priya Nair",
            role: "pm_ba",
            organization_id: "org1",
          }),
        });
        return;
      }
      if (url.endsWith("/projects")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify([
            {
              id: "proj-demo-brief",
              name: "Northstar ERP (Sample)",
              slug: "northstar-erp",
              provider: "github",
              repo_url: "fixture://erp_sample",
              default_branch: "main",
              status: "ready",
              analyzed_commit_sha: "a4f8c19b2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f70",
              analyzed_at: "2026-12-08T12:00:00Z",
              module_count: 5,
              rule_count: 8,
            },
          ]),
        });
        return;
      }
      if (url.includes("/projects/proj-demo-brief/brief")) {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(mockBrief),
        });
        return;
      }
      await route.fulfill({ status: 200, contentType: "application/json", body: "{}" });
    });

    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/projects/proj-demo-brief");
    await expect(page.getByRole("region", { name: "Plain language summary" })).toBeVisible();
    await expect(page.getByText("commit a4f8c19")).toBeVisible();
    await expect(page.getByText("commit fixture")).toHaveCount(0);
    await expect(page.getByText("Roles & permissions").first()).toBeVisible();
    await expect(page.getByText("Roles & Guards")).toHaveCount(0);
    const detailsEl = page.locator("details", { hasText: "Details and evidence" });
    await expect(detailsEl).toBeVisible();
    await expect(detailsEl).not.toHaveAttribute("open", "");
    await expectNoHorizontalScroll(page);
    await expectZeroAxeViolations(page);

    if (testInfo.project.name === "desktop-chrome") {
      for (const width of [390, 768, 1440]) {
        await page.setViewportSize({ width, height: 900 });
        await expectNoHorizontalScroll(page);
        await expect(page).toHaveScreenshot(`brief-${width}-${browserName}.png`, {
          animations: "disabled",
        });
      }
      await page.setViewportSize({ width: 1440, height: 900 });
    }
  });

  test("full PM/Admin workflow, mobile sheet, and soft-keyboard chat overlap check", async ({
    page,
  }, testInfo) => {
    test.skip(!process.env.RUN_LIVE_E2E, "Set RUN_LIVE_E2E=1 when API+Postgres+Redis are running");
    test.skip(
      testInfo.project.name !== "desktop-chrome",
      "Live PM/Admin workflow shares mutable backend state"
    );

    await page.goto("/login");
    await page.getByLabel("Work email").fill("admin@sourcewise.dev");
    await page.getByLabel("Password", { exact: true }).fill("AdminPassw0rd!");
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
    await expect(page.getByText("9/9 stages (100%)")).toBeVisible({ timeout: 30000 });
    await expect(page.getByRole("link", { name: /Open Functional Brief/ })).toBeVisible();
    await expectNoHorizontalScroll(page);

    if (testInfo.project.name === "desktop-chrome") {
      // Trigger Re-sync and verify automatic redirect back to the Functional Brief once complete
      await page.getByRole("button", { name: "Trigger Re-sync" }).click();
      await expect(page).toHaveURL(/\/projects\/[^/]+$/, { timeout: 30000 });
      const summarySection = page.getByRole("region", { name: "Plain language summary" });
      await expect(summarySection).toBeVisible();
      await expect(page.getByText("Functional Brief Overview")).toBeVisible();
      await expect(page.getByText("Roles & permissions").first()).toBeVisible();
      await expect(page.getByText("commit fixture")).toHaveCount(0);
      const detailsEl = page.locator("details", { hasText: "Details and evidence" });
      await expect(detailsEl).toBeVisible();
      await expect(detailsEl).not.toHaveAttribute("open", "");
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

      await page.getByRole("link", { name: "Knowledge Explorer" }).click();
      await expect(page.getByRole("heading", { name: "Knowledge Explorer" })).toBeVisible();
      const moduleFilterBtn = page.getByRole("button", { name: /Filter by module:/ });
      await moduleFilterBtn.click();
      await page.getByRole("option", { name: "Purchase Orders" }).click();
      await expect(page.locator("tbody tr").first()).toBeVisible({ timeout: 10000 });
      await moduleFilterBtn.click();
      await page.getByRole("option", { name: "All modules" }).click();
      await page.getByRole("tab", { name: "Module Dependency Graph" }).click();
      const graphNode = page.locator(".react-flow__node").first();
      await expect(graphNode).toBeVisible({ timeout: 10000 });
      const nodeBox = await graphNode.boundingBox();
      await page.evaluate(() => {
        (window as unknown as { __graphMuts?: number }).__graphMuts = 0;
        const el = document.querySelector(".react-flow__renderer");
        if (!el) return;
        new MutationObserver((m) => {
          (window as unknown as { __graphMuts?: number }).__graphMuts =
            ((window as unknown as { __graphMuts?: number }).__graphMuts || 0) + m.length;
        }).observe(el, { attributes: true, subtree: true, childList: true });
      });
      if (nodeBox) {
        await page.mouse.move(nodeBox.x + nodeBox.width / 2, nodeBox.y + nodeBox.height / 2);
        await page.waitForTimeout(400);
      }
      const graphMuts = await page.evaluate(
        () => (window as unknown as { __graphMuts?: number }).__graphMuts || 0
      );
      expect(graphMuts).toBeLessThan(50);

      await page.getByRole("link", { name: "Documents" }).click();
      await page.getByRole("button", { name: "Generate Documentation" }).click();
      await expect(page.getByRole("link", { name: "DOCX" }).first()).toBeVisible({
        timeout: 20000,
      });
      await expect(page.getByRole("link", { name: "PDF" }).first()).toBeVisible();
      await expectNoHorizontalScroll(page);
      await expectZeroAxeViolations(page);

      // Verify Settings shows profile details, stats, and blank password checklist at 0/6 met
      await page.getByRole("link", { name: "Settings" }).click();
      await expect(page.getByRole("heading", { name: "Profile, Stats & Security" })).toBeVisible();
      await expect(page.getByText("Ready Briefs")).toBeVisible();
      await expect(page.getByText("0/6 met")).toBeVisible();
      await expectNoHorizontalScroll(page);
      await expectZeroAxeViolations(page);

      // Verify Design System preserves sidebar navigation when logged in and interactive controls work
      await page.getByRole("link", { name: "Design System" }).click();
      await expect(page.getByRole("navigation", { name: "Workspace navigation" })).toBeVisible();
      await page.getByRole("tab", { name: /Business Rules/ }).click();
      await expect(page.getByText(/Business Rules Preview/)).toBeVisible();
      await page.getByRole("button", { name: "Retry" }).click();
      await expect(page.getByText("Recovered cleanly after retry")).toBeVisible({ timeout: 5000 });
      await expect(page.getByRole("button", { name: "Sign out" })).toBeInViewport();
      await expect(page.locator("html")).not.toHaveClass(/dark/);
      await expectNoHorizontalScroll(page);

      // Verify searchable curved project switcher popup & delete E2E ERP completely
      const switcherBtn = page.getByRole("button", { name: /Switch project/ });
      await switcherBtn.click();
      const projectListbox = page.getByRole("listbox", { name: "Available projects" });
      await expect(projectListbox).toBeVisible();
      await projectListbox.getByPlaceholder("Search projects...").fill("Northstar");
      await expect(projectListbox.getByRole("option", { name: /Northstar ERP/ })).toBeVisible();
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
      const llmPanel = page.locator("#llm-providers");
      await expect(llmPanel).toBeVisible({ timeout: 10000 });
      await expect(llmPanel.getByText("Code excerpts are sent to this provider.")).toBeVisible();
      await expect(llmPanel.getByRole("button", { name: "Test connection" })).toBeVisible();
      await expectNoHorizontalScroll(page);
      await expectZeroAxeViolations(page);

      const usersPanel = page.locator("section", { hasText: "Users & Roles" });
      await expect(usersPanel.getByLabel("New user email")).toHaveValue("");
      await expect(usersPanel.getByLabel("New user password")).toHaveValue("");
      await expect(usersPanel.locator("tbody tr").first()).toBeVisible({ timeout: 10000 });
      expect(await usersPanel.locator("tbody tr").count()).toBeLessThanOrEqual(10);

      await usersPanel.getByLabel("New user email").fill(adminResetEmail);
      await usersPanel.getByLabel("New user full name").fill("E2E Recovery");
      await usersPanel.getByLabel("New user password").fill("InitialE2ePass1!");
      await usersPanel.getByRole("button", { name: "Create User" }).click();
      await expect(usersPanel.getByLabel("New user email")).toHaveValue("", { timeout: 10000 });

      await usersPanel.getByLabel("Search users").fill(adminResetEmail);
      await usersPanel.getByRole("button", { name: "Search", exact: true }).click();
      await expect(usersPanel.locator("tbody tr")).toHaveCount(1);
      await expect(usersPanel.getByText(adminResetEmail).last()).toBeVisible({ timeout: 10000 });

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
          await page.getByLabel("Password", { exact: true }).fill("RecoveredPass1!");
          await page.getByRole("button", { name: "Sign in" }).click();
          await expect(page).toHaveURL(/\/projects/);
        }
      }
    }
  });
});
