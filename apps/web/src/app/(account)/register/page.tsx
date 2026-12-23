import { EmailLinkForm } from "@/components/email-link-form";

export default function Register() {
  return (
    <EmailLinkForm
      title="Create an account"
      intro="We will email you a link to choose a password. That also confirms the address is yours."
      action="Email me a link"
      endpoint="/auth/register"
      sent="We sent a message to"
    />
  );
}
