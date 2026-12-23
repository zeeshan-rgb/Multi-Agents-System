import { expect, test } from "@playwright/test";
import { createAccount, emailedLink, PASSWORD, signIn } from "./helpers";

test("an owner sets up an organization and a teammate joins it", async ({ page, browser }) => {
  await test.step("register and create the organization", async () => {
    await createAccount(page, "ada@example.com", "Ada Obi");
    await signIn(page, "ada@example.com");
    await page.getByLabel("Organization name").fill("Northwind Labs");
    await page.getByRole("button", { name: "Create organization" }).click();
    await expect(page.getByRole("heading", { name: "Northwind Labs" })).toBeVisible();
    await expect(page.getByText("Not available yet")).toBeVisible();
  });

  await test.step("invite a teammate", async () => {
    await page.getByRole("link", { name: "Members", exact: true }).click();
    await page.getByLabel("Email").fill("sam@example.com");
    await page.getByLabel("Role", { exact: true }).selectOption("viewer");
    await page.getByRole("button", { name: "Send invitation" }).click();
    await expect(page.getByText("Invitation sent to sam@example.com.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Cancel invitation for sam@example.com" })).toBeVisible();
  });

  const other = await browser.newContext();
  const sam = await other.newPage();
  await test.step("the teammate opens the invitation, registers and joins", async () => {
    await sam.goto(await emailedLink("sam@example.com", "You have been invited"));
    await expect(sam.getByRole("link", { name: "Create an account" })).toBeVisible();
    expect(sam.url()).not.toContain("token"); // not left in the address bar
    await createAccount(sam, "sam@example.com", "Sam Lee");
    await signIn(sam, "sam@example.com");
    await sam.getByRole("button", { name: "Join organization" }).click();
    await expect(sam.getByRole("heading", { name: "Northwind Labs" })).toBeVisible();
    await expect(sam.getByText("You are a viewer here.")).toBeVisible();
  });

  await test.step("a viewer sees no controls they cannot use", async () => {
    const nav = sam.getByRole("navigation", { name: "Main" });
    await expect(nav.getByRole("link")).toHaveText(["Overview", "Members", "Workspaces", "Settings"]);
    await nav.getByRole("link", { name: "Members" }).click();
    await expect(sam.getByText("sam@example.com").first()).toBeVisible();
    await expect(sam.getByRole("button", { name: "Send invitation" })).toHaveCount(0);
    await expect(sam.getByRole("button", { name: /Remove/ })).toHaveCount(0);
  });

  await test.step("change the teammate's role, then remove them", async () => {
    await page.reload();
    await page.getByLabel("Role for Sam Lee").selectOption("admin");
    await expect(page.getByText("Sam Lee is now Admin.")).toBeVisible();
    await sam.reload();
    await expect(sam.getByRole("button", { name: "Send invitation" })).toBeVisible();
    await page.getByRole("button", { name: "Remove Sam Lee" }).click();
    await page.getByRole("button", { name: "Remove member" }).click();
    await expect(page.getByText("Sam Lee was removed.")).toBeVisible();
    await sam.reload();
    await expect(sam.getByRole("heading", { name: "Organization not found" })).toBeVisible();
  });

  await test.step("manage workspaces", async () => {
    await page.getByRole("link", { name: "Workspaces", exact: true }).click();
    await expect(page.getByRole("button", { name: "Delete Main" })).toHaveCount(0); // the last one stays
    await page.getByRole("textbox", { name: "Name" }).fill("main");
    await page.getByRole("button", { name: "Add workspace" }).click();
    await expect(page.getByRole("alert").getByText("already exists")).toBeVisible();
    await page.getByRole("textbox", { name: "Name" }).fill("Billing");
    await page.getByRole("button", { name: "Add workspace" }).click();
    await page.getByRole("button", { name: "Rename Billing" }).click();
    await page.getByLabel("Workspace name").fill("Payments");
    await page.getByRole("button", { name: "Save name" }).click();
    await page.getByRole("button", { name: "Delete Payments" }).click();
    await page.getByRole("button", { name: "Delete workspace" }).click();
    await expect(page.getByText("Payments")).toHaveCount(0);
  });

  await test.step("rename the organization; the last owner cannot leave", async () => {
    await page.getByRole("link", { name: "Settings" }).click();
    await page.getByLabel("Organization name").fill("Northwind");
    await page.getByRole("button", { name: "Save name" }).click();
    await expect(page.getByText("Name saved.")).toBeVisible();
    await expect(page.getByLabel("Organization", { exact: true }).locator("option:checked")).toHaveText(
      "Northwind",
    );
    await page.getByRole("button", { name: "Leave organization" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Leave organization" }).click();
    await expect(page.getByText("needs at least one owner")).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).click();
  });

  await test.step("every change is in the activity log", async () => {
    await page.getByRole("link", { name: "Activity" }).click();
    for (const line of [
      "Ada Obi renamed the organization to Northwind",
      "Ada Obi deleted a workspace",
      "Ada Obi removed a former member",
      "Ada Obi invited sam@example.com as Viewer",
      "Ada Obi created the organization Northwind Labs",
    ]) {
      await expect(page.getByText(line, { exact: true })).toBeVisible();
    }
  });
  await other.close();
});

test("signing in and recovering an account", async ({ page }) => {
  await createAccount(page, "kim@example.com", "Kim Roe");
  await signIn(page, "kim@example.com", "the wrong password");
  await expect(page.getByText("The email or password is wrong.")).toBeVisible();

  await page.goto("/forgot-password");
  await page.getByLabel("Email").fill("kim@example.com");
  await page.getByRole("button", { name: "Email me a link" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
  const link = await emailedLink("kim@example.com", "Choose a new password");
  await page.goto(link);
  await expect(page.getByLabel("Your name")).toHaveCount(0);
  await page.getByLabel("Password").fill("a different long password");
  await page.getByRole("button", { name: "Save password" }).click();
  await expect(page.getByText("Your password is set")).toBeVisible();
  await signIn(page, "kim@example.com", PASSWORD);
  await expect(page.getByText("The email or password is wrong.")).toBeVisible();
  await signIn(page, "kim@example.com", "a different long password");
  await expect(page.getByRole("heading", { name: "Set up your organization" })).toBeVisible();

  const cookie = (await page.context().cookies()).find((c) => c.name === "abp_session");
  expect(cookie?.httpOnly).toBe(true);
});

test("signed-out visitors go to sign in and return to the same page, never to another site", async ({
  page,
}) => {
  await createAccount(page, "lee@example.com", "Lee Park");
  await signIn(page, "lee@example.com");
  await page.getByLabel("Organization name").fill("Lee Co");
  await page.getByRole("button", { name: "Create organization" }).click();
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  const settings = page.url();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.goto(settings);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await signIn(page, "lee@example.com");
  await expect(page).toHaveURL(settings);

  for (const bad of ["https://evil.example/", "//evil.example/", "/\\evil.example/", "javascript:alert(1)"]) {
    await page.goto(`/login?next=${encodeURIComponent(bad)}`);
    await signIn(page, "lee@example.com");
    await expect(page.getByRole("heading", { name: "Lee Co" })).toBeVisible();
    expect(new URL(page.url()).origin).toBe("http://localhost:3411");
  }
});

test("pages fit a phone and errors offer a way forward", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await createAccount(page, "mia@example.com", "Mia Long");
  await signIn(page, "mia@example.com");
  await page
    .getByLabel("Organization name")
    .fill("A company with quite a long name for a small phone screen");
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByText("Not available yet")).toBeVisible();
  const base = page.url();
  for (const path of ["", "/members", "/workspaces", "/ai", "/activity", "/settings"]) {
    await page.goto(base + path);
    await expect(page.getByRole("main").getByRole("heading").first()).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, path).toBeLessThanOrEqual(0);
  }
  await page.route("**/api/organizations/*/workspaces", (route) => route.abort(), { times: 1 });
  await page.goto(`${base}/workspaces`);
  await expect(page.getByText("Could not reach the server.")).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByText("Main", { exact: true })).toBeVisible();
});
