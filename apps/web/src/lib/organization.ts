"use client";

import { createContext, useContext } from "react";
import type { OrganizationDetail, User } from "./api";

type Value = { organization: OrganizationDetail; me: User; reload: () => void };

export const OrganizationContext = createContext<Value | null>(null);

export function useOrganization() {
  const value = useContext(OrganizationContext);
  if (!value) throw new Error("useOrganization must be used inside an organization page");
  return {
    ...value,
    path: `/organizations/${value.organization.id}`,
    /** Hides controls only. The API checks every request again. */
    can: (permission: string) => value.organization.permissions.includes(permission),
  };
}
