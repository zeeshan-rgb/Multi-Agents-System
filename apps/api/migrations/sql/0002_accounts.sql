-- Accounts, sign-in support, roles and permissions.

CREATE TABLE account_tokens (                 -- one-time links that let someone choose a password
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  token_hash bytea NOT NULL UNIQUE, expires_at timestamptz NOT NULL, used_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON account_tokens (user_id);
CREATE INDEX ON sessions (user_id);
CREATE TABLE auth_events (                    -- sign-in history; belongs to a person, not an organization
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id uuid REFERENCES users ON DELETE SET NULL,
  event text NOT NULL, ip text, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON auth_events (user_id, created_at DESC);
CREATE TABLE rate_limits (
  bucket text NOT NULL, window_start timestamptz NOT NULL, hits int NOT NULL,
  PRIMARY KEY (bucket, window_start)
);
GRANT SELECT, INSERT, UPDATE ON account_tokens TO auth_user;
GRANT SELECT, INSERT ON auth_events TO auth_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON rate_limits TO auth_user;

-- The tenant role may see only people who belong to the current organization.
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE users FORCE ROW LEVEL SECURITY;
CREATE POLICY auth_all ON users TO auth_user USING (true) WITH CHECK (true);
CREATE POLICY fellow_members ON users FOR SELECT TO app_user USING
  (EXISTS (SELECT 1 FROM organization_members m WHERE m.user_id = users.id AND m.org_id = current_org_id()));
GRANT SELECT (email) ON users TO app_user;

ALTER TABLE invitations ADD COLUMN invited_by uuid NOT NULL REFERENCES users, ADD COLUMN revoked_at timestamptz;
CREATE UNIQUE INDEX invitations_one_pending ON invitations (org_id, email) WHERE accepted_at IS NULL AND revoked_at IS NULL;

-- A deleted workspace's name can be used again.
ALTER TABLE workspaces DROP CONSTRAINT workspaces_org_id_name_key;
CREATE UNIQUE INDEX workspaces_live_name ON workspaces (org_id, lower(name)) WHERE deleted_at IS NULL;

INSERT INTO roles VALUES
  ('owner','Organization Owner'),('admin','Administrator'),('manager','Manager'),
  ('developer','Developer'),('analyst','Analyst'),('viewer','Viewer');
INSERT INTO permissions VALUES
  ('org.view','View the organization, its workspaces and results'),
  ('data.query','Ask data questions'),
  ('engineering.run','Run engineering tasks'),
  ('agents.edit','Edit agents and workflows'),
  ('approvals.decide','Approve or reject actions'),
  ('integrations.manage','Manage connections and keys'),
  ('members.view','View members'),
  ('members.manage','Invite, change and remove members'),
  ('workspaces.manage','Create, rename and delete workspaces'),
  ('org.manage','Change organization settings, policies and limits'),
  ('audit.view','View the audit log'),
  ('billing.manage','Manage billing'),
  ('org.own','Appoint and remove owners, delete the organization');
INSERT INTO role_permissions (role_code, permission_code)
  SELECT r, p FROM (VALUES
    ('viewer',    ARRAY['org.view','members.view']),
    ('analyst',   ARRAY['org.view','members.view','data.query']),
    ('developer', ARRAY['org.view','members.view','data.query','engineering.run','agents.edit']),
    ('manager',   ARRAY['org.view','members.view','data.query','engineering.run','agents.edit','approvals.decide'])
  ) AS x(r, ps), unnest(ps) AS p
  UNION ALL SELECT 'admin', code FROM permissions WHERE code <> 'org.own'
  UNION ALL SELECT 'owner', code FROM permissions;
