-- Behaviour checks for the core schema. test_schema.py runs this file on a migrated throwaway database.
-- Any failed check raises an error.
\set QUIET on
SET client_min_messages = notice;

-- expect_error(sql, sqlstate): passes only if the statement fails for the expected reason.
CREATE FUNCTION expect_error(label text, stmt text, want text) RETURNS void LANGUAGE plpgsql AS $$
DECLARE got text := 'none';
BEGIN
  BEGIN EXECUTE stmt; EXCEPTION WHEN OTHERS THEN got := SQLSTATE; END;
  IF got <> want THEN RAISE EXCEPTION 'FAIL %: wanted %, got %', label, want, got USING ERRCODE = 'P0001'; END IF;
  RAISE NOTICE 'PASS %', label;
END $$;
CREATE FUNCTION expect_eq(label text, got bigint, want bigint) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF got IS DISTINCT FROM want THEN RAISE EXCEPTION 'FAIL %: wanted %, got %', label, want, got; END IF;
  RAISE NOTICE 'PASS %', label;
END $$;

INSERT INTO roles VALUES ('owner','Organization Owner') ON CONFLICT DO NOTHING;
INSERT INTO permissions VALUES ('data.query','Run read-only queries'),('repo.write','Change a repository') ON CONFLICT DO NOTHING;
INSERT INTO models (id,provider,model_name,display_name,input_usd_per_mtok,output_usd_per_mtok,cached_input_usd_per_mtok,cache_write_usd_per_mtok,price_effective_from,price_checked_on)
  VALUES ('00000000-0000-0000-0000-0000000000f1','anthropic','test-model','Test',1,1,1,1,'2026-01-01','2026-01-01');
INSERT INTO tool_definitions (id,code,version,tier,required_permission,input_schema,output_schema,timeout_seconds)
  VALUES ('00000000-0000-0000-0000-0000000000e1','repo.merge',1,'human_approval','repo.write','{}','{}',30);
INSERT INTO users (id,email,display_name) VALUES
  ('00000000-0000-0000-0000-00000000000a','a@example.test','A'),('00000000-0000-0000-0000-00000000000b','b@example.test','B');

SET ROLE app_user;
-- Tenant A
SET app.org_id = 'aaaaaaaa-0000-0000-0000-000000000000';
INSERT INTO organizations (id,name,slug) VALUES (current_org_id(),'Org A','org-a');
INSERT INTO organization_members (org_id,user_id,role_code) VALUES (current_org_id(),'00000000-0000-0000-0000-00000000000a','owner');
INSERT INTO workspaces (id,org_id,name) VALUES ('aaaaaaaa-0000-0000-0000-000000000001',current_org_id(),'Main');
INSERT INTO tasks (id,org_id,workspace_id,engine,objective,budget_usd,correlation_id,idempotency_key)
  VALUES ('aaaaaaaa-0000-0000-0000-000000000010',current_org_id(),'aaaaaaaa-0000-0000-0000-000000000001','platform','A task',1,gen_random_uuid(),'k1');
-- Tenant B
SET app.org_id = 'bbbbbbbb-0000-0000-0000-000000000000';
INSERT INTO organizations (id,name,slug) VALUES (current_org_id(),'Org B','org-b');
INSERT INTO organization_members (org_id,user_id,role_code) VALUES (current_org_id(),'00000000-0000-0000-0000-00000000000b','owner');
INSERT INTO workspaces (id,org_id,name) VALUES ('bbbbbbbb-0000-0000-0000-000000000001',current_org_id(),'Main');

-- 1. Tenant isolation, acting as B
SELECT expect_eq('B cannot see A tasks', (SELECT count(*) FROM tasks), 0);
SELECT expect_eq('B sees only its own workspace', (SELECT count(*) FROM workspaces), 1);
WITH u AS (UPDATE tasks SET objective='stolen' RETURNING 1) SELECT expect_eq('B cannot update A tasks', (SELECT count(*) FROM u), 0);
SELECT expect_error('B cannot insert rows for A', $q$INSERT INTO workspaces (org_id,name) VALUES ('aaaaaaaa-0000-0000-0000-000000000000','x')$q$, '42501');
SELECT expect_error('B cannot reference A workspace', $q$INSERT INTO tasks (org_id,workspace_id,engine,objective,budget_usd,correlation_id,idempotency_key)
  VALUES (current_org_id(),'aaaaaaaa-0000-0000-0000-000000000001','platform','x',1,gen_random_uuid(),'k')$q$, '23503');
SELECT expect_error('B cannot parent onto A task', $q$INSERT INTO tasks (org_id,workspace_id,parent_task_id,engine,objective,budget_usd,correlation_id,idempotency_key)
  VALUES (current_org_id(),'bbbbbbbb-0000-0000-0000-000000000001','aaaaaaaa-0000-0000-0000-000000000010','platform','x',1,gen_random_uuid(),'k')$q$, '23503');
SELECT expect_error('app role cannot read password hashes', 'SELECT password_hash FROM users', '42501');
SET app.org_id = '';
SELECT expect_eq('no context sees no tasks', (SELECT count(*) FROM tasks), 0);
SELECT expect_eq('no context sees no organizations', (SELECT count(*) FROM organizations), 0);
SET app.user_id = '00000000-0000-0000-0000-00000000000a';
SELECT expect_eq('user lists only their own organization', (SELECT count(*) FROM organizations), 1);
SET app.user_id = '';

-- 2. Task lifecycle, acting as A
SET app.org_id = 'aaaaaaaa-0000-0000-0000-000000000000';
SELECT expect_error('created cannot jump to completed', $q$UPDATE tasks SET status='completed'$q$, '23514');
UPDATE tasks SET status='queued'; UPDATE tasks SET status='running';
UPDATE tasks SET status='waiting_approval'; UPDATE tasks SET status='running';
SELECT expect_eq('approval wait can resume', (SELECT count(*) FROM tasks WHERE status='running'), 1);
SELECT expect_error('duplicate idempotency key is rejected', $q$INSERT INTO tasks (org_id,workspace_id,engine,objective,budget_usd,correlation_id,idempotency_key)
  VALUES (current_org_id(),'aaaaaaaa-0000-0000-0000-000000000001','platform','x',1,gen_random_uuid(),'k1')$q$, '23505');

-- 3. Delegation depth
INSERT INTO tasks (id,org_id,workspace_id,parent_task_id,depth,engine,objective,budget_usd,correlation_id,idempotency_key)
SELECT ('aaaaaaaa-0000-0000-0000-00000000001'||n)::uuid, current_org_id(),'aaaaaaaa-0000-0000-0000-000000000001',
  ('aaaaaaaa-0000-0000-0000-00000000001'||n-1)::uuid, 0,'platform','child',1,gen_random_uuid(),'c'||n FROM generate_series(1,3) n ORDER BY n;
SELECT expect_eq('depth is computed, not trusted', (SELECT max(depth) FROM tasks), 3);
SELECT expect_error('fourth delegation level is rejected', $q$INSERT INTO tasks (org_id,workspace_id,parent_task_id,engine,objective,budget_usd,correlation_id,idempotency_key)
  VALUES (current_org_id(),'aaaaaaaa-0000-0000-0000-000000000001','aaaaaaaa-0000-0000-0000-000000000013','platform','x',1,gen_random_uuid(),'c4')$q$, '23514');

-- 4. Approvals
INSERT INTO approvals (id,org_id,task_id,action,action_payload,action_hash,risk,expires_at) VALUES
 ('aaaaaaaa-0000-0000-0000-000000000020',current_org_id(),'aaaaaaaa-0000-0000-0000-000000000010','repo.merge','{}','\x01','high',now()+interval '1 hour');
CREATE TEMP TABLE run_sql (q text);
INSERT INTO run_sql VALUES ($q$INSERT INTO tool_executions (org_id,task_id,tool_id,tier,action_hash,approval_id,input_redacted)
  VALUES (current_org_id(),'aaaaaaaa-0000-0000-0000-000000000010','00000000-0000-0000-0000-0000000000e1','human_approval',%L,%L,'{}')$q$);
SELECT expect_error('gated tool without approval is rejected', format(q,'\x01',NULL), '23514') FROM run_sql;
SELECT expect_error('pending approval cannot be spent', format(q,'\x01','aaaaaaaa-0000-0000-0000-000000000020'), '23514') FROM run_sql;
SELECT expect_error('approval cannot be created pre-approved', $q$INSERT INTO approvals (org_id,task_id,action,action_payload,action_hash,risk,expires_at,status,decided_by,decided_at)
  VALUES (current_org_id(),'aaaaaaaa-0000-0000-0000-000000000010','x','{}','\x02','low',now()+interval '1 hour','approved','00000000-0000-0000-0000-00000000000a',now())$q$, '23514');
SELECT expect_error('approving needs a named human', $q$UPDATE approvals SET status='approved'$q$, '23514');
UPDATE approvals SET status='approved', decided_by='00000000-0000-0000-0000-00000000000a', decided_at=now();
SELECT expect_error('approval is for one exact action', format(q,'\x99','aaaaaaaa-0000-0000-0000-000000000020'), '23503') FROM run_sql;
DO $$ BEGIN EXECUTE (SELECT format(q,'\x01','aaaaaaaa-0000-0000-0000-000000000020') FROM run_sql); END $$;
SELECT expect_eq('approved action runs', (SELECT count(*) FROM tool_executions), 1);
SELECT expect_error('approval cannot be spent twice', format(q,'\x01','aaaaaaaa-0000-0000-0000-000000000020'), '23505') FROM run_sql;
SELECT expect_error('decided approval is final', $q$UPDATE approvals SET status='rejected'$q$, '23514');

-- 5. Published versions are frozen
INSERT INTO workflows (id,org_id,workspace_id,name) VALUES ('aaaaaaaa-0000-0000-0000-000000000030',current_org_id(),'aaaaaaaa-0000-0000-0000-000000000001','wf');
INSERT INTO workflow_versions (id,org_id,workflow_id,version,trigger_kind) VALUES ('aaaaaaaa-0000-0000-0000-000000000031',current_org_id(),'aaaaaaaa-0000-0000-0000-000000000030',1,'manual');
INSERT INTO workflow_nodes (org_id,workflow_version_id,node_key,kind) VALUES (current_org_id(),'aaaaaaaa-0000-0000-0000-000000000031','gate','approval');
UPDATE workflow_versions SET published_at = now();
SELECT expect_error('published workflow cannot change', $q$UPDATE workflow_versions SET trigger_kind='event'$q$, '23514');
SELECT expect_error('published workflow cannot gain nodes', $q$INSERT INTO workflow_nodes (org_id,workflow_version_id,node_key,kind) VALUES (current_org_id(),'aaaaaaaa-0000-0000-0000-000000000031','n2','join')$q$, '23514');
SELECT expect_error('published workflow cannot lose nodes', $q$DELETE FROM workflow_nodes$q$, '23514');

-- 6. Audit log is append-only
INSERT INTO audit_logs (org_id,actor_kind,action,target_kind) VALUES (current_org_id(),'system','test','none');
SELECT expect_error('app role cannot edit the audit log', $q$UPDATE audit_logs SET action='x'$q$, '42501');
RESET ROLE;
SELECT expect_error('owner cannot delete from the audit log', $q$DELETE FROM audit_logs$q$, '42501');

-- 7. Every tenant table is covered
SELECT expect_eq('every table with org_id forces row-level security', (
  SELECT count(*) FROM pg_class c JOIN pg_attribute a ON a.attrelid=c.oid AND a.attname='org_id'
  WHERE c.relkind='r' AND c.relnamespace='public'::regnamespace AND NOT (c.relrowsecurity AND c.relforcerowsecurity)), 0);
SELECT count(*) AS tables_created FROM pg_tables WHERE schemaname='public';
