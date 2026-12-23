import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, type Page } from "@playwright/test";

const MAIL = join(__dirname, "..", ".e2e", "mail");
export const PASSWORD = "a long test password";

/**
 * The link in the email with this subject. The API writes development mail to files.
 * Never pick "the newest" instead: two emails can be written within the same second.
 */
export async function emailedLink(address: string, subject: string): Promise<string> {
  let link = "";
  await expect(() => {
    const files = existsSync(MAIL) ? readdirSync(MAIL) : [];
    const mail = files
      .map((f) => readFileSync(join(MAIL, f), "utf8"))
      .find((m) => m.includes(`To: ${address}`) && m.includes(`Subject: ${subject}`));
    // Undo quoted-printable wrapping of long lines.
    const text = mail?.replace(/=\r?\n/g, "").replace(/=3D/g, "=") ?? "";
    link = text.match(/http:\/\/localhost:3411\S+#token=\S+/)?.[0] ?? "";
    expect(link).not.toBe("");
  }).toPass({ timeout: 10_000 });
  return link;
}

export async function createAccount(page: Page, email: string, name: string) {
  await page.goto("/register");
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Email me a link" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
  await page.goto(await emailedLink(email, "Finish creating your account"));
  await page.getByLabel("Your name").fill(name);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Your password is set")).toBeVisible();
}

export async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}
