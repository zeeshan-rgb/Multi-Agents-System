import type { Role } from "./api";

export const ROLES: Record<Role, { name: string; can: string }> = {
  owner: { name: "Owner", can: "do everything, including appoint other owners" },
  admin: { name: "Admin", can: "manage people, workspaces and settings" },
  manager: { name: "Manager", can: "approve what agents ask to do, and run work" },
  developer: { name: "Developer", can: "run engineering tasks and edit agents" },
  analyst: { name: "Analyst", can: "ask questions about data" },
  viewer: { name: "Viewer", can: "see results" },
};

export const ROLE_ORDER = Object.keys(ROLES) as Role[];
