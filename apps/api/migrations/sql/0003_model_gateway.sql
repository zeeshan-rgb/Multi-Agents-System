-- Model gateway: provider keys, approved models, cost reservations, spending records.

------------------------------------------------------------------ models and prices
-- Prices are US dollars per million tokens. A price change is a new row with a later price_effective_from,
-- so old usage keeps pointing at the price it was charged.
ALTER TABLE models
  ADD COLUMN display_name text NOT NULL,
  ADD COLUMN cached_input_usd_per_mtok numeric(12,6) NOT NULL CHECK (cached_input_usd_per_mtok >= 0),
  ADD COLUMN cache_write_usd_per_mtok numeric(12,6) NOT NULL CHECK (cache_write_usd_per_mtok >= 0),
  ADD COLUMN long_prompt_tokens int CHECK (long_prompt_tokens > 0),   -- longer prompts cost more for the whole call
  ADD COLUMN long_input_multiplier numeric(6,3) NOT NULL DEFAULT 1 CHECK (long_input_multiplier >= 1),
  ADD COLUMN long_output_multiplier numeric(6,3) NOT NULL DEFAULT 1 CHECK (long_output_multiplier >= 1),
  ADD COLUMN price_checked_on date NOT NULL;

-- Sources, read on 2026-12-23:
--   https://platform.claude.com/docs/en/about-claude/pricing
--   https://developers.openai.com/api/docs/pricing
--   https://aistudio.google.com/docs/pricing  (cache writes cost 1.25x from 2027-01-12; we ask Google not to write)
INSERT INTO models (provider, model_name, display_name, input_usd_per_mtok, output_usd_per_mtok,
    cached_input_usd_per_mtok, cache_write_usd_per_mtok, long_prompt_tokens, long_input_multiplier,
    long_output_multiplier, price_effective_from, price_checked_on) VALUES
  ('anthropic','claude-opus-5-6',  'Claude Opus 5.6',   4,    20,   0.20,  5,     NULL,   1, 1,   '2026-12-01','2026-12-23'),
  ('anthropic','claude-sonnet-5-6','Claude Sonnet 5.6', 2,    10,   0.10,  2.5,   NULL,   1, 1,   '2026-12-01','2026-12-23'),
  ('anthropic','claude-haiku-5-5', 'Claude Haiku 5.5',  0.10, 0.50, 0.01,  0.125, 100000, 5, 5,   '2026-12-01','2026-12-23'),
  ('openai',   'gpt-6.3-astra',    'GPT-6.3 Astra',     8,    40,   0.40,  10,    272000, 2, 1.5, '2026-12-01','2026-12-23'),
  ('openai',   'gpt-6.2-sol',      'GPT-6.2 Sol',       2,    10,   0.10,  2.5,   272000, 2, 1.5, '2026-12-01','2026-12-23'),
  ('openai',   'gpt-6.1-terra',    'GPT-6.1 Terra',     1,    5,    0.05,  1.25,  272000, 2, 1.5, '2026-12-01','2026-12-23'),
  ('openai',   'gpt-6-luna',       'GPT-6 Luna',        0.10, 0.50, 0.01,  0.125, 272000, 2, 1.5, '2026-12-01','2026-12-23'),
  ('google',   'gemini-4-carbon',  'Gemini Carbon',     4,    20,   0.20,  5,     NULL,   1, 1,   '2026-12-01','2026-12-23'),
  ('google',   'gemini-4-neon',    'Gemini Neon',       3,    15,   0.15,  3.75,  NULL,   1, 1,   '2026-12-01','2026-12-23'),
  ('google',   'gemini-4-hydrogen','Gemini Hydrogen',   1.5,  7.5,  0.075, 1.875, NULL,   1, 1,   '2026-12-01','2026-12-23'),
  ('google',   'gemini-3.5-flash-lite','Gemini 3.5 Flash-Lite', 0.3, 2.5, 0.03, 0.3, NULL, 1, 1, '2026-12-01','2026-12-23');

------------------------------------------------------------------ keys and approved models
INSERT INTO integrations VALUES
  ('anthropic','Anthropic (Claude)','available'),('openai','OpenAI','available'),('google','Google (Gemini)','available');
CREATE UNIQUE INDEX one_ai_key_per_workspace ON integration_connections (org_id, workspace_id, integration_code)
  WHERE deleted_at IS NULL AND integration_code IN ('anthropic','openai','google');

CREATE TABLE workspace_models (
  org_id uuid NOT NULL, workspace_id uuid NOT NULL,
  provider text NOT NULL, model_name text NOT NULL,
  approved_by uuid REFERENCES users, created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, workspace_id, provider, model_name),
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id)
);

------------------------------------------------------------------ spending
-- The highest possible cost of a call that has started. It counts against the limits until the call is settled.
CREATE TABLE model_reservations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id uuid NOT NULL, workspace_id uuid NOT NULL, task_id uuid,
  model_id uuid NOT NULL REFERENCES models, fallback_from_model_id uuid REFERENCES models,
  requested_by uuid REFERENCES users, purpose text NOT NULL CHECK (purpose IN ('trial','agent')),
  call_id uuid NOT NULL, attempt int NOT NULL CHECK (attempt > 0),
  amount_usd numeric(14,8) NOT NULL CHECK (amount_usd >= 0),
  created_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL,
  FOREIGN KEY (org_id, workspace_id) REFERENCES workspaces (org_id, id),
  FOREIGN KEY (org_id, task_id) REFERENCES tasks (org_id, id)
);
CREATE INDEX ON model_reservations (org_id);

ALTER TABLE model_usage
  ADD COLUMN call_id uuid NOT NULL DEFAULT gen_random_uuid(),         -- attempts of one call share it
  ADD COLUMN attempt int NOT NULL DEFAULT 1 CHECK (attempt > 0),
  ADD COLUMN fallback_from_model_id uuid REFERENCES models,
  ADD COLUMN requested_by uuid REFERENCES users,
  ADD COLUMN purpose text NOT NULL DEFAULT 'agent' CHECK (purpose IN ('trial','agent')),
  ADD COLUMN cache_write_tokens bigint NOT NULL DEFAULT 0 CHECK (cache_write_tokens >= 0),
  ADD COLUMN cost_is_estimate boolean NOT NULL DEFAULT false,         -- we could not learn the real cost
  ADD COLUMN error_code text, ADD COLUMN provider_request_id text,
  DROP CONSTRAINT model_usage_outcome_check,
  ADD CONSTRAINT model_usage_outcome_check CHECK (outcome IN ('ok','refused','rate_limited','error','timeout','unknown')),
  ADD CONSTRAINT model_usage_cached_check CHECK (cached_input_tokens + cache_write_tokens <= input_tokens);

------------------------------------------------------------------ isolation
DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['workspace_models','model_reservations'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (org_id = current_org_id()) WITH CHECK (org_id = current_org_id())', t);
    EXECUTE format('GRANT SELECT, INSERT, DELETE ON %I TO app_user', t);
  END LOOP;
END $$;
