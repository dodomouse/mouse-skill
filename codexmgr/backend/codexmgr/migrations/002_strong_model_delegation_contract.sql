-- Strong-model delegation compatibility migration.
--
-- The historical agent count columns remain readable for old databases, but
-- they no longer define scheduling, admission, or completion. New delegation
-- evidence is keyed by a real assignment and runtime identity.

ALTER TABLE habit_runs
ADD COLUMN real_parallel_required INTEGER NOT NULL DEFAULT 0;

ALTER TABLE habit_runs
ADD COLUMN delegation_mode TEXT NOT NULL DEFAULT 'single_agent_fallback'
  CHECK(delegation_mode IN ('single_agent_fallback', 'parallel_independent'));

ALTER TABLE habit_runs
ADD COLUMN delegation_status TEXT NOT NULL DEFAULT 'allowed'
  CHECK(delegation_status IN ('allowed', 'blocked'));

ALTER TABLE habit_agents
ADD COLUMN assignment_id TEXT;

ALTER TABLE habit_agents
ADD COLUMN owned_paths_json TEXT NOT NULL DEFAULT '[]';

ALTER TABLE habit_agents
ADD COLUMN dependencies_json TEXT NOT NULL DEFAULT '[]';

ALTER TABLE habit_agents
ADD COLUMN acceptance_json TEXT NOT NULL DEFAULT '[]';

ALTER TABLE habit_agents
ADD COLUMN integration_owner TEXT;

ALTER TABLE habit_agents
ADD COLUMN result_reference TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS idx_habit_agents_assignment
ON habit_agents(habit_run_id, assignment_id)
WHERE assignment_id IS NOT NULL;
