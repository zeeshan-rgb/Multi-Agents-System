import { EmailLinkForm } from "@/components/email-link-form";

export default function ForgotPassword() {
  return (
    <EmailLinkForm
      title="Choose a new password"
      intro="Enter your address and we will email you a link."
      action="Email me a link"
      endpoint="/auth/password-reset"
      sent="If there is an account, we sent a link to"
    />
  );
}
