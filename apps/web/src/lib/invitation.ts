// The emailed link may be opened before the person has an account. Keep the invitation until it is used.
// It is useless to anyone who is not signed in with the invited email address.
const KEY = "pending-invitation";

export const pendingInvitation = {
  get: () => window.localStorage.getItem(KEY),
  set: (token: string) => window.localStorage.setItem(KEY, token),
  clear: () => window.localStorage.removeItem(KEY),
};

/** Reads a one-time token from the address and removes it from the address bar and history. */
export function takeTokenFromAddress(): string | null {
  const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
  if (token) window.history.replaceState(null, "", window.location.pathname + window.location.search);
  return token;
}
