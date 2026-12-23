# API

**Status: implemented for Phase 1.** While the API runs in development, the full description is at `/docs`.

- Sign-in uses an HTTP-only cookie. Writes from any site other than our web app are refused.
- Something you may not see returns `404`, exactly as if it did not exist. Something you can see but may not do returns `403`.
- Too many attempts returns `429`. Rejected input returns `422` and never repeats the submitted values.
- Every endpoint declares who may call it. The app does not start if one does not.

| Endpoint | Who |
| --- | --- |
| `GET /health` | anyone |
| `POST /auth/register` | anyone |
| `POST /auth/password-reset` | anyone |
| `POST /auth/set-password` | anyone |
| `POST /auth/login` | anyone |
| `POST /auth/logout` | signed in |
| `GET /me` | signed in |
| `GET /organizations` | signed in |
| `POST /organizations` | signed in |
| `GET /organizations/{org_id}` | `org.view` |
| `PATCH /organizations/{org_id}` | `org.manage` |
| `GET /organizations/{org_id}/workspaces` | `org.view` |
| `POST /organizations/{org_id}/workspaces` | `workspaces.manage` |
| `PATCH /organizations/{org_id}/workspaces/{workspace_id}` | `workspaces.manage` |
| `DELETE /organizations/{org_id}/workspaces/{workspace_id}` | `workspaces.manage` |
| `GET /organizations/{org_id}/members` | `members.view` |
| `PATCH /organizations/{org_id}/members/{member_id}` | `members.manage` |
| `DELETE /organizations/{org_id}/members/{member_id}` | `members.manage` |
| `POST /organizations/{org_id}/leave` | `org.view` |
| `GET /organizations/{org_id}/invitations` | `members.manage` |
| `POST /organizations/{org_id}/invitations` | `members.manage` |
| `DELETE /organizations/{org_id}/invitations/{invitation_id}` | `members.manage` |
| `POST /invitations/accept` | signed in |
| `GET /organizations/{org_id}/audit-log` | `audit.view` |
