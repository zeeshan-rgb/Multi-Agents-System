-- Core schema. PostgreSQL 16+. Applied by Alembic revision 0001; change it only through a new migration.
-- Run as the schema owner. The application connects as app_user, which cannot bypass row-level security.

CREATE EXTENSION IF NOT EXISTS citext;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user') THEN
    CREATE ROLE app_user NOLOGIN NOSUPERUSER NOBYPASSRLS;
  END IF;
END $$;

-- Request context. Set per transaction with SET LOCAL; unset means no rows are visible.
CREATE FUNCTION current_org_id() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT NULLIF(current_setting('app.org_id', true), '')::uuid $$;
CREATE FUNCTION current_user_id() RETURNS uuid LANGUAGE sql STABLE AS
  $$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$;

------------------------------------------------------------------ enums
CREATE TYPE task_status AS ENUM
  ('created','queued','running','waiting_approval','completed','failed','cancelled','expired');
CREATE TYPE workflow_run_status AS ENUM
  ('created','queued','running','waiting_approval','paused','completed','failed','cancelled','expired');
CREATE TYPE approval_status AS ENUM ('pending','approved','rejected','expired','cancelled');
CREATE TYPE autonomy_tier AS ENUM ('automatic','controlled','human_approval');
CREATE TYPE engine_kind AS ENUM ('platform','data_intelligence','software_engineering');

------------------------------------------------------------------ global reference data (no tenant data)
CREATE TABLE roles (
  code text PRIMARY KEY, name text NOT NULL
);
CREATE TABLE permissions (
  code text PRIMARY KEY, description text NOT NULL
);
CREATE TABLE role_permissions (
  role_code text NOT NULL REFERENCES roles, permission_code text NOT NULL REFERENCES permissions,
  PRIMARY KEY (role_code, permission_code)
);
CREATE TABLE plans (
  code text PRIMARY KEY, name text NOT NULL, is_active boolean NOT NULL DEFAULT true
  -- No price column: pricing is not validated and will live with the billing provider.
);
CREATE TABLE entitlements (
  plan_code text NOT NULL REFERENCES plans, feature text NOT NULL,
  limit_value bigint CHECK (limit_value >= 0),          -- NULL = unlimited
  PRIMARY KEY (plan_code, feature)
);
CREATE TABLE integrations (
  code text PRIMARY KEY, name text NOT NULL,
  status text NOT NULL CHECK (status IN ('planned','beta','available','retired'))
);
CREATE TABLE tool_definitions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL, version int NOT NULL CHECK (version > 0),
  integration_code text REFERENCES integrations,
  tier autonomy_tier NOT NULL, required_permission text NOT NULL REFERENCES permissions,
  input_schema jsonb NOT NULL, output_schema jsonb NOT NULL,
  timeout_seconds int NOT NULL CHECK (timeout_seconds > 0),
  UNIQUE (code, version)
);
CREATE TABLE models (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  provider text NOT NULL CHECK (provider IN ('anthropic','openai','google')),
  model_name text NOT NULL,
  input_usd_per_mtok numeric(12,6) NOT NULL CHECK (input_usd_per_mtok >= 0),
  output_usd_per_mtok numeric(12,6) NOT NULL CHECK (output_usd_per_mtok >= 0),
  price_effective_from date NOT NULL, is_enabled boolean NOT NULL DEFAULT true,
  UNIQUE (provider, model_name, price_effective_from)
);

------------------------------------------------------------------ identity
CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email citext NOT NULL UNIQUE, password_hash text, display_name text NOT NULL,
  email_verified_at timestamptz, disabled_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE sessions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  token_hash bytea NOT NULL UNIQUE, expires_at timestamptz NOT NULL, revoked_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE organizations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL, slug citext NOT NULL UNIQUE, deleted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE organization_members (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL REFERENCES organizations, user_id uuid NOT NULL REFERENCES users,
  role_code text NOT NULL REFERENCES roles,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, user_id)
);
CREATE INDEX ON organization_members (user_id);
CREATE TABLE invitations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL REFERENCES organizations, email citext NOT NULL,
  role_code text NOT NULL REFERENCES roles, token_hash bytea NOT NULL UNIQUE,
  expires_at timestamptz NOT NULL, accepted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE workspaces (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL REFERENCES organizations, name text NOT NULL, deleted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id), UNIQUE (org_id, name)
);

------------------------------------------------------------------ secrets and connections
CREATE TABLE secrets (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL REFERENCES organizations,
  ciphertext bytea NOT NULL, wrapped_key bytea NOT NULL, key_id text NOT NULL,  -- envelope encryption
  display_hint text NOT NULL CHECK (length(display_hint) <= 8),                 -- e.g. last 4 characters
  created_at timestamptz NOT NULL DEFAULT now(), rotated_at timestamptz,
  UNIQUE (org_id, id)
);
CREATE TABLE integration_connections (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workspace_id uuid NOT NULL,
  integration_code text NOT NULL REFERENCES integrations, name text NOT NULL,
  secret_id uuid, scopes text[] NOT NULL DEFAULT '{}', config jsonb NOT NULL DEFAULT '{}',
  health text NOT NULL DEFAULT 'untested' CHECK (health IN ('untested','healthy','failing','revoked')),
  last_checked_at timestamptz, deleted_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id),
  FOREIGN KEY (org_id, secret_id) REFERENCES secrets (org_id, id)
);

------------------------------------------------------------------ agents
CREATE TABLE agents (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workspace_id uuid NOT NULL,
  name text NOT NULL, description text NOT NULL DEFAULT '', department text NOT NULL,
  engine engine_kind NOT NULL,
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','paused','retired')),
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id), UNIQUE (org_id, workspace_id, name),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id)
);
CREATE TABLE agent_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, agent_id uuid NOT NULL, version int NOT NULL CHECK (version > 0),
  model_id uuid NOT NULL REFERENCES models, model_config jsonb NOT NULL DEFAULT '{}',
  instructions text NOT NULL, input_schema jsonb NOT NULL, output_schema jsonb NOT NULL,
  max_tier autonomy_tier NOT NULL DEFAULT 'automatic',
  timeout_seconds int NOT NULL CHECK (timeout_seconds BETWEEN 1 AND 3600),
  max_steps int NOT NULL CHECK (max_steps BETWEEN 1 AND 200),
  budget_usd numeric(12,6) NOT NULL CHECK (budget_usd > 0),
  published_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id), UNIQUE (agent_id, version),
  FOREIGN KEY (org_id, agent_id) REFERENCES agents (org_id, id)
);
CREATE TABLE agent_version_tools (
  org_id uuid NOT NULL, agent_version_id uuid NOT NULL,
  tool_id uuid NOT NULL REFERENCES tool_definitions, connection_id uuid,
  PRIMARY KEY (agent_version_id, tool_id),
  FOREIGN KEY (org_id, agent_version_id) REFERENCES agent_versions (org_id, id),
  FOREIGN KEY (org_id, connection_id) REFERENCES integration_connections (org_id, id)
);

------------------------------------------------------------------ workflows
CREATE TABLE workflows (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workspace_id uuid NOT NULL, name text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id), UNIQUE (org_id, workspace_id, name),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id)
);
CREATE TABLE workflow_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workflow_id uuid NOT NULL, version int NOT NULL CHECK (version > 0),
  trigger_kind text NOT NULL CHECK (trigger_kind IN ('manual','schedule','event')),
  trigger_config jsonb NOT NULL DEFAULT '{}', published_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id), UNIQUE (workflow_id, version),
  FOREIGN KEY (org_id, workflow_id) REFERENCES workflows (org_id, id)
);
CREATE TABLE workflow_nodes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workflow_version_id uuid NOT NULL, node_key text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('agent','tool','condition','approval','parallel','join')),
  agent_version_id uuid, tool_id uuid REFERENCES tool_definitions,
  config jsonb NOT NULL DEFAULT '{}', position jsonb NOT NULL DEFAULT '{}',
  UNIQUE (org_id, workflow_version_id, id), UNIQUE (workflow_version_id, node_key),
  CHECK ((kind = 'agent') = (agent_version_id IS NOT NULL)),
  CHECK ((kind = 'tool') = (tool_id IS NOT NULL)),
  FOREIGN KEY (org_id, workflow_version_id) REFERENCES workflow_versions (org_id, id),
  FOREIGN KEY (org_id, agent_version_id) REFERENCES agent_versions (org_id, id)
);
CREATE TABLE workflow_edges (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workflow_version_id uuid NOT NULL,
  from_node_id uuid NOT NULL, to_node_id uuid NOT NULL, branch text NOT NULL DEFAULT 'default',
  CHECK (from_node_id <> to_node_id), UNIQUE (from_node_id, to_node_id, branch),
  -- Both ends must be in the same version of the same tenant. Cycles are rejected at publish time.
  FOREIGN KEY (org_id, workflow_version_id, from_node_id) REFERENCES workflow_nodes (org_id, workflow_version_id, id),
  FOREIGN KEY (org_id, workflow_version_id, to_node_id) REFERENCES workflow_nodes (org_id, workflow_version_id, id)
);
CREATE TABLE workflow_executions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workspace_id uuid NOT NULL, workflow_version_id uuid NOT NULL,
  status workflow_run_status NOT NULL DEFAULT 'created', temporal_workflow_id text UNIQUE,
  input jsonb NOT NULL DEFAULT '{}', error jsonb,
  budget_usd numeric(12,6) NOT NULL CHECK (budget_usd > 0),
  started_by uuid REFERENCES users, started_at timestamptz, finished_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id),
  FOREIGN KEY (org_id, workflow_version_id) REFERENCES workflow_versions (org_id, id)
);

------------------------------------------------------------------ tasks and agent runs
CREATE TABLE tasks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workspace_id uuid NOT NULL,
  parent_task_id uuid, depth int NOT NULL DEFAULT 0 CHECK (depth BETWEEN 0 AND 3),
  workflow_execution_id uuid, engine engine_kind NOT NULL,
  objective text NOT NULL, success_criteria jsonb NOT NULL DEFAULT '[]',
  status task_status NOT NULL DEFAULT 'created',
  input jsonb NOT NULL DEFAULT '{}', output jsonb, error jsonb,
  budget_usd numeric(12,6) NOT NULL CHECK (budget_usd > 0),
  correlation_id uuid NOT NULL, idempotency_key text NOT NULL,
  created_by uuid REFERENCES users, deadline_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id), UNIQUE (org_id, idempotency_key),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id),
  FOREIGN KEY (org_id, parent_task_id) REFERENCES tasks (org_id, id),
  FOREIGN KEY (org_id, workflow_execution_id) REFERENCES workflow_executions (org_id, id)
);
CREATE INDEX ON tasks (org_id, workspace_id, status, created_at DESC);
CREATE INDEX ON tasks (org_id, parent_task_id);
CREATE TABLE agent_executions (                        -- one row per assignment attempt
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, task_id uuid NOT NULL, agent_version_id uuid NOT NULL,
  attempt int NOT NULL DEFAULT 1 CHECK (attempt > 0),
  status text NOT NULL DEFAULT 'running' CHECK (status IN ('running','succeeded','failed','cancelled','timed_out')),
  output jsonb, error jsonb, trace_id text,
  started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
  UNIQUE (org_id, id), UNIQUE (task_id, agent_version_id, attempt),
  FOREIGN KEY (org_id, task_id) REFERENCES tasks (org_id, id),
  FOREIGN KEY (org_id, agent_version_id) REFERENCES agent_versions (org_id, id)
);
CREATE TABLE workflow_execution_steps (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workflow_execution_id uuid NOT NULL,
  workflow_version_id uuid NOT NULL, node_id uuid NOT NULL,
  task_id uuid, attempt int NOT NULL DEFAULT 1,
  status text NOT NULL CHECK (status IN ('pending','running','waiting_approval','succeeded','failed','skipped','cancelled')),
  output jsonb, error jsonb, started_at timestamptz, finished_at timestamptz,
  UNIQUE (workflow_execution_id, node_id, attempt),
  FOREIGN KEY (org_id, workflow_execution_id) REFERENCES workflow_executions (org_id, id),
  FOREIGN KEY (org_id, workflow_version_id, node_id) REFERENCES workflow_nodes (org_id, workflow_version_id, id),
  FOREIGN KEY (org_id, task_id) REFERENCES tasks (org_id, id)
);
CREATE TABLE task_messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workspace_id uuid NOT NULL, task_id uuid NOT NULL,
  schema_version int NOT NULL, message_type text NOT NULL,
  source_agent_id uuid, target_agent_id uuid,           -- NULL source = platform or user
  payload jsonb NOT NULL, requires_approval boolean NOT NULL DEFAULT false,
  correlation_id uuid NOT NULL, causation_id uuid, idempotency_key text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, idempotency_key),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id),
  FOREIGN KEY (org_id, task_id) REFERENCES tasks (org_id, id),
  FOREIGN KEY (org_id, source_agent_id) REFERENCES agents (org_id, id),
  FOREIGN KEY (org_id, target_agent_id) REFERENCES agents (org_id, id)
);
CREATE INDEX ON task_messages (org_id, task_id, created_at);

------------------------------------------------------------------ events (transactional outbox)
CREATE TABLE events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workspace_id uuid NOT NULL,
  event_type text NOT NULL, schema_version int NOT NULL, source text NOT NULL,
  payload jsonb NOT NULL, correlation_id uuid NOT NULL, causation_id uuid,
  idempotency_key text NOT NULL, occurred_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id), UNIQUE (org_id, idempotency_key),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id)
);
CREATE TABLE event_deliveries (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, event_id uuid NOT NULL, consumer text NOT NULL,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','delivered','dead')),
  attempts int NOT NULL DEFAULT 0, next_attempt_at timestamptz NOT NULL DEFAULT now(),
  last_error text, delivered_at timestamptz,
  UNIQUE (event_id, consumer),
  FOREIGN KEY (org_id, event_id) REFERENCES events (org_id, id)
);
CREATE INDEX ON event_deliveries (next_attempt_at) WHERE status = 'pending';

------------------------------------------------------------------ governance
CREATE TABLE policies (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL REFERENCES organizations, workspace_id uuid,
  tool_code text NOT NULL, tier autonomy_tier NOT NULL,   -- may only raise a tool's tier; enforced in the policy engine
  approver_role text NOT NULL REFERENCES roles,
  created_by uuid NOT NULL REFERENCES users, created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE NULLS NOT DISTINCT (org_id, workspace_id, tool_code),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id)
);
CREATE TABLE execution_limits (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL REFERENCES organizations, workspace_id uuid,
  metric text NOT NULL, period text NOT NULL CHECK (period IN ('run','day','month')),
  limit_value numeric(18,6) NOT NULL CHECK (limit_value >= 0),
  UNIQUE NULLS NOT DISTINCT (org_id, workspace_id, metric, period),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id)
);
CREATE TABLE approvals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, task_id uuid NOT NULL, requested_by_agent_id uuid,
  action text NOT NULL, action_payload jsonb NOT NULL,
  action_hash bytea NOT NULL,                             -- SHA-256 of tool, version, connection and arguments
  evidence jsonb NOT NULL DEFAULT '[]', risk text NOT NULL,
  status approval_status NOT NULL DEFAULT 'pending',
  expires_at timestamptz NOT NULL, decided_by uuid REFERENCES users, decided_at timestamptz, reason text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, id), UNIQUE (org_id, id, action_hash),
  CHECK (status NOT IN ('approved','rejected') OR (decided_by IS NOT NULL AND decided_at IS NOT NULL)),
  FOREIGN KEY (org_id, task_id) REFERENCES tasks (org_id, id),
  FOREIGN KEY (org_id, requested_by_agent_id) REFERENCES agents (org_id, id)
);
CREATE INDEX ON approvals (org_id, status, created_at);
CREATE TABLE tool_executions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, task_id uuid NOT NULL, agent_execution_id uuid,
  tool_id uuid NOT NULL REFERENCES tool_definitions, connection_id uuid,
  tier autonomy_tier NOT NULL, action_hash bytea NOT NULL,
  approval_id uuid UNIQUE,                                -- an approval can be spent once
  input_redacted jsonb NOT NULL, output_summary jsonb, error jsonb,
  status text NOT NULL DEFAULT 'running' CHECK (status IN ('running','succeeded','failed','denied','timed_out')),
  started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
  CHECK (tier <> 'human_approval' OR approval_id IS NOT NULL OR status = 'denied'),
  FOREIGN KEY (org_id, task_id) REFERENCES tasks (org_id, id),
  FOREIGN KEY (org_id, agent_execution_id) REFERENCES agent_executions (org_id, id),
  FOREIGN KEY (org_id, connection_id) REFERENCES integration_connections (org_id, id),
  -- The action that runs must be exactly the action that was approved.
  FOREIGN KEY (org_id, approval_id, action_hash) REFERENCES approvals (org_id, id, action_hash)
);
CREATE TABLE audit_logs (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org_id uuid NOT NULL,                                   -- no foreign key: the log outlives the organization
  actor_kind text NOT NULL CHECK (actor_kind IN ('user','agent','system')), actor_id uuid,
  action text NOT NULL, target_kind text NOT NULL, target_id uuid,
  details jsonb NOT NULL DEFAULT '{}', correlation_id uuid, ip inet,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON audit_logs (org_id, created_at DESC);

------------------------------------------------------------------ commercial
CREATE TABLE subscriptions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL UNIQUE REFERENCES organizations, plan_code text NOT NULL REFERENCES plans,
  status text NOT NULL CHECK (status IN ('trialing','active','past_due','cancelled')),
  external_ref text, current_period_end timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE model_usage (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workspace_id uuid NOT NULL, task_id uuid, agent_execution_id uuid,
  model_id uuid NOT NULL REFERENCES models, credential_source text NOT NULL CHECK (credential_source IN ('customer','platform')),
  input_tokens bigint NOT NULL CHECK (input_tokens >= 0), output_tokens bigint NOT NULL CHECK (output_tokens >= 0),
  cached_input_tokens bigint NOT NULL DEFAULT 0 CHECK (cached_input_tokens >= 0),
  cost_usd numeric(14,8) NOT NULL CHECK (cost_usd >= 0), latency_ms int NOT NULL CHECK (latency_ms >= 0),
  outcome text NOT NULL CHECK (outcome IN ('ok','refused','rate_limited','error','timeout')),
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id),
  FOREIGN KEY (org_id, task_id) REFERENCES tasks (org_id, id),
  FOREIGN KEY (org_id, agent_execution_id) REFERENCES agent_executions (org_id, id)
);
CREATE INDEX ON model_usage (org_id, created_at);
CREATE INDEX ON model_usage (org_id, task_id);
CREATE TABLE usage_records (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL REFERENCES organizations, workspace_id uuid,
  metric text NOT NULL, quantity numeric(18,6) NOT NULL CHECK (quantity >= 0),
  idempotency_key text NOT NULL, occurred_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, idempotency_key),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id)
);

------------------------------------------------------------------ state rules
CREATE TABLE task_status_transitions (from_status task_status, to_status task_status, PRIMARY KEY (from_status, to_status));
INSERT INTO task_status_transitions VALUES
  ('created','queued'),('created','cancelled'),('created','expired'),
  ('queued','running'),('queued','cancelled'),('queued','expired'),
  ('running','waiting_approval'),('running','completed'),('running','failed'),('running','cancelled'),('running','expired'),
  ('waiting_approval','running'),('waiting_approval','failed'),('waiting_approval','cancelled'),('waiting_approval','expired');
CREATE TABLE workflow_status_transitions (from_status workflow_run_status, to_status workflow_run_status, PRIMARY KEY (from_status, to_status));
INSERT INTO workflow_status_transitions
  SELECT from_status::text::workflow_run_status, to_status::text::workflow_run_status FROM task_status_transitions;
INSERT INTO workflow_status_transitions VALUES
  ('running','paused'),('paused','running'),('paused','cancelled'),('paused','expired');

CREATE FUNCTION enforce_status_transition() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE ok boolean;
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF NEW.status::text <> 'created' THEN RAISE EXCEPTION 'new % must start as created', TG_TABLE_NAME USING ERRCODE = 'check_violation'; END IF;
    RETURN NEW;
  END IF;
  IF NEW.status = OLD.status THEN RETURN NEW; END IF;
  EXECUTE format('SELECT EXISTS (SELECT 1 FROM %I WHERE from_status = $1 AND to_status = $2)', TG_ARGV[0])
    INTO ok USING OLD.status, NEW.status;
  IF NOT ok THEN RAISE EXCEPTION 'illegal % transition: % -> %', TG_TABLE_NAME, OLD.status, NEW.status USING ERRCODE = 'check_violation'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER tasks_status BEFORE INSERT OR UPDATE ON tasks
  FOR EACH ROW EXECUTE FUNCTION enforce_status_transition('task_status_transitions');
CREATE TRIGGER workflow_executions_status BEFORE INSERT OR UPDATE ON workflow_executions
  FOR EACH ROW EXECUTE FUNCTION enforce_status_transition('workflow_status_transitions');

-- Depth always follows the parent, so an agent cannot reset it to delegate forever.
CREATE FUNCTION set_task_depth() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF NEW.parent_task_id IS DISTINCT FROM OLD.parent_task_id OR NEW.depth <> OLD.depth THEN
      RAISE EXCEPTION 'task parent and depth cannot change' USING ERRCODE = 'check_violation';
    END IF;
  ELSIF NEW.parent_task_id IS NULL THEN NEW.depth := 0;
  ELSE SELECT depth + 1 INTO NEW.depth FROM tasks WHERE org_id = NEW.org_id AND id = NEW.parent_task_id;
    IF NEW.depth IS NULL THEN RAISE EXCEPTION 'parent task not found' USING ERRCODE = 'foreign_key_violation'; END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER tasks_depth BEFORE INSERT OR UPDATE ON tasks FOR EACH ROW EXECUTE FUNCTION set_task_depth();

-- Decided approvals are final, and only an approved, unexpired one can be spent.
CREATE FUNCTION guard_approval() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status <> 'pending' THEN RAISE EXCEPTION 'approval already decided' USING ERRCODE = 'check_violation'; END IF;
  IF NEW.status = 'approved' AND OLD.expires_at <= now() THEN RAISE EXCEPTION 'approval expired' USING ERRCODE = 'check_violation'; END IF;
  IF (NEW.org_id, NEW.task_id, NEW.action, NEW.action_payload, NEW.action_hash, NEW.expires_at)
     IS DISTINCT FROM (OLD.org_id, OLD.task_id, OLD.action, OLD.action_payload, OLD.action_hash, OLD.expires_at) THEN
    RAISE EXCEPTION 'approval request cannot be edited' USING ERRCODE = 'check_violation'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER approvals_guard BEFORE UPDATE ON approvals FOR EACH ROW EXECUTE FUNCTION guard_approval();
CREATE FUNCTION approval_starts_pending() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status <> 'pending' THEN RAISE EXCEPTION 'approval must start as pending' USING ERRCODE = 'check_violation'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER approvals_start BEFORE INSERT ON approvals FOR EACH ROW EXECUTE FUNCTION approval_starts_pending();
CREATE FUNCTION require_spendable_approval() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF (NEW.approval_id, NEW.action_hash, NEW.tier, NEW.task_id, NEW.tool_id)
       IS DISTINCT FROM (OLD.approval_id, OLD.action_hash, OLD.tier, OLD.task_id, OLD.tool_id)
       OR (OLD.status = 'denied' AND NEW.status <> 'denied') THEN
      RAISE EXCEPTION 'tool execution identity cannot change' USING ERRCODE = 'check_violation'; END IF;
    RETURN NEW;
  END IF;
  IF NEW.approval_id IS NOT NULL AND NOT EXISTS (
      SELECT 1 FROM approvals a WHERE a.org_id = NEW.org_id AND a.id = NEW.approval_id
        AND a.task_id = NEW.task_id AND a.status = 'approved' AND a.expires_at > now()) THEN
    RAISE EXCEPTION 'approval is not valid for this action' USING ERRCODE = 'check_violation'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER tool_executions_approval BEFORE INSERT OR UPDATE ON tool_executions
  FOR EACH ROW EXECUTE FUNCTION require_spendable_approval();

-- Published versions never change, so an edit cannot alter a running workflow or agent.
CREATE FUNCTION block_published_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.published_at IS NOT NULL THEN RAISE EXCEPTION 'published % cannot change', TG_TABLE_NAME USING ERRCODE = 'check_violation'; END IF;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;
CREATE TRIGGER agent_versions_frozen BEFORE UPDATE OR DELETE ON agent_versions FOR EACH ROW EXECUTE FUNCTION block_published_change();
CREATE TRIGGER workflow_versions_frozen BEFORE UPDATE OR DELETE ON workflow_versions FOR EACH ROW EXECUTE FUNCTION block_published_change();
CREATE FUNCTION block_published_child_change() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent uuid; frozen boolean;
BEGIN
  FOREACH parent IN ARRAY ARRAY[
    CASE WHEN TG_OP <> 'INSERT' THEN (to_jsonb(OLD) ->> TG_ARGV[1])::uuid END,
    CASE WHEN TG_OP <> 'DELETE' THEN (to_jsonb(NEW) ->> TG_ARGV[1])::uuid END] LOOP
    EXECUTE format('SELECT published_at IS NOT NULL FROM %I WHERE id = $1', TG_ARGV[0]) INTO frozen USING parent;
    IF frozen THEN RAISE EXCEPTION 'parent version is published' USING ERRCODE = 'check_violation'; END IF;
  END LOOP;
  RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;
CREATE TRIGGER workflow_nodes_frozen BEFORE INSERT OR UPDATE OR DELETE ON workflow_nodes
  FOR EACH ROW EXECUTE FUNCTION block_published_child_change('workflow_versions','workflow_version_id');
CREATE TRIGGER workflow_edges_frozen BEFORE INSERT OR UPDATE OR DELETE ON workflow_edges
  FOR EACH ROW EXECUTE FUNCTION block_published_child_change('workflow_versions','workflow_version_id');
CREATE TRIGGER agent_version_tools_frozen BEFORE INSERT OR UPDATE OR DELETE ON agent_version_tools
  FOR EACH ROW EXECUTE FUNCTION block_published_child_change('agent_versions','agent_version_id');

CREATE FUNCTION block_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege'; END $$;
CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION block_change();
CREATE TRIGGER audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs FOR EACH STATEMENT EXECUTE FUNCTION block_change();

------------------------------------------------------------------ row-level security and grants
GRANT USAGE ON SCHEMA public TO app_user;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO app_user;   -- tenant tables are filtered by the policies below
DO $$ DECLARE t text; BEGIN
  FOR t IN SELECT c.table_name FROM information_schema.columns c JOIN information_schema.tables b USING (table_schema, table_name)
           WHERE c.table_schema = 'public' AND c.column_name = 'org_id' AND b.table_type = 'BASE TABLE' LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (org_id = current_org_id()) WITH CHECK (org_id = current_org_id())', t);
    EXECUTE format('GRANT INSERT, UPDATE, DELETE ON %I TO app_user', t);
  END LOOP;
END $$;
REVOKE UPDATE, DELETE ON audit_logs, model_usage, usage_records, events, task_messages FROM app_user;
REVOKE DELETE ON approvals, tool_executions, tasks, agent_executions, workflow_executions, workflow_execution_steps, subscriptions FROM app_user;

-- A signed-in user can list their own memberships before choosing an organization.
CREATE POLICY own_memberships ON organization_members FOR SELECT USING (user_id = current_user_id());
ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organizations FORCE ROW LEVEL SECURITY;
CREATE POLICY current_org ON organizations USING (id = current_org_id()) WITH CHECK (id = current_org_id());
CREATE POLICY own_orgs ON organizations FOR SELECT USING
  (EXISTS (SELECT 1 FROM organization_members m WHERE m.org_id = organizations.id AND m.user_id = current_user_id()));
GRANT INSERT, UPDATE ON organizations TO app_user;

-- Users and sessions are not tenant data. Only the auth module's role may read them directly.
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'auth_user') THEN
    CREATE ROLE auth_user NOLOGIN NOSUPERUSER NOBYPASSRLS;
  END IF;
END $$;
REVOKE ALL ON users, sessions FROM app_user;
GRANT USAGE ON SCHEMA public TO auth_user;
GRANT SELECT, INSERT, UPDATE ON users, sessions TO auth_user;
GRANT SELECT (id, display_name) ON users TO app_user;
