import { expect, test } from "@playwright/test";
import { createAccount, signIn } from "./helpers";

// The API used here has a test double in place of the providers. No real AI call is made.
const GOOD = "sk-ant-api03-test-double-key-AAAA";
const WRONG = "sk-ant-api03-wrong-key-XXXX";

test("an owner connects a provider, sets a limit and tries a model", async ({ page }) => {
  await createAccount(page, "ivy@example.com", "Ivy Tan");
  await signIn(page, "ivy@example.com");
  await page.getByLabel("Organization name").fill("Ivy Labs");
  await page.getByRole("button", { name: "Create organization" }).click();
  await page.getByRole("link", { name: "AI", exact: true }).click();
  const todo = page.getByText("Before AI can be used here");
  await expect(todo).toBeVisible();

  await test.step("a wrong key is stored, checked and reported without showing it", async () => {
    await page.getByRole("button", { name: "Add Anthropic (Claude) key" }).click();
    const field = page.getByLabel("Anthropic (Claude) API key");
    await expect(field).toHaveAttribute("type", "password");
    await field.fill("sk-proj-this-is-an-openai-key");
    await page.getByRole("button", { name: "Save key" }).click();
    await expect(page.getByText("belongs to a different provider")).toBeVisible();
    await field.fill(WRONG);
    await page.getByRole("button", { name: "Save key" }).click();
    await expect(page.getByText("The provider did not accept this key.")).toBeVisible();
    await expect(page.getByText("Fix the key for Anthropic (Claude).")).toBeVisible();
    await expect(page.getByText("XXXX", { exact: true })).toBeVisible();
    expect(await page.content()).not.toContain(WRONG);
  });

  await test.step("the right key works", async () => {
    await page.getByRole("button", { name: "Replace Anthropic (Claude) key" }).click();
    await page.getByLabel("Anthropic (Claude) API key").fill(GOOD);
    await page.getByRole("button", { name: "Save key" }).click();
    await expect(page.getByText("The provider accepted this key.")).toBeVisible();
    await expect(page.getByText("Working", { exact: true })).toBeVisible();
  });

  await test.step("nothing is sent before a limit is set", async () => {
    await page.getByRole("checkbox", { name: /Claude Sonnet 5.6/ }).check();
    await page.getByRole("button", { name: "Save models" }).click();
    await expect(page.getByText("Models saved.")).toBeVisible();
    await page.getByRole("button", { name: "Send message" }).click();
    await expect(page.getByText("Set a monthly spending limit for the organization first.")).toBeVisible();
  });

  await test.step("with a limit, the answer and its cost are shown and recorded", async () => {
    await page.getByLabel("Whole organization, per month").fill("5");
    await page.getByRole("button", { name: "Save limits" }).click();
    await expect(page.getByText("Limits saved.")).toBeVisible();
    await expect(todo).toHaveCount(0);
    await page.getByRole("button", { name: "Send message" }).click();
    await expect(page.getByText("This is a test reply, not a real model.")).toBeVisible();
    await expect(page.getByText(/Cost \$0.0007 for 100 tokens in and 50 out/)).toBeVisible();
    await expect(page.getByText("$0.0007 used so far this month")).toBeVisible();
    await expect(page.getByRole("region", { name: "Latest calls" }).getByText("Answered")).toBeVisible();
  });

  await test.step("a call that might go over the limit is stopped", async () => {
    await page.getByLabel("Whole organization, per month").fill("0.01");
    await page.getByRole("button", { name: "Save limits" }).click();
    await expect(page.getByText("Limits saved.")).toBeVisible();
    await page.getByRole("button", { name: "Send message" }).click();
    await expect(page.getByText(/Not sent: this could cost up to/)).toBeVisible();
  });

  await test.step("it fits a phone, and the key can be removed", async () => {
    await page.setViewportSize({ width: 360, height: 740 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    if (process.env.SHOTS) {
      await page.screenshot({ path: `${process.env.SHOTS}/ai-phone.png`, fullPage: true });
      await page.setViewportSize({ width: 1280, height: 900 });
      await page.screenshot({ path: `${process.env.SHOTS}/ai-desktop.png`, fullPage: true });
    }
    await page.getByRole("button", { name: "Remove Anthropic (Claude) key" }).click();
    await page.getByRole("button", { name: "Remove key" }).click();
    await expect(page.getByRole("button", { name: "Add Anthropic (Claude) key" })).toBeVisible();
  });

  await test.step("the activity log says who did what", async () => {
    await page.getByRole("link", { name: "Activity" }).click();
    for (const line of [
      "Ivy Tan removed the key for Anthropic (Claude)",
      "Ivy Tan set the AI spending limit per month for the organization to $0.01",
      "Ivy Tan approved Claude Sonnet 5.6",
      "Ivy Tan replaced the key for Anthropic (Claude)",
    ]) {
      await expect(page.getByText(line, { exact: true })).toBeVisible();
    }
  });
});
