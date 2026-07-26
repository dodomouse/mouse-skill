-- Current codexmgr schema snapshot.
-- Runtime initialization applies migrations/*.sql; keep this snapshot aligned with the migration-built schema.
CREATE TABLE IF NOT EXISTS schema_meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS codex_processes (
  process_id TEXT PRIMARY KEY,
  process_no TEXT UNIQUE,
  pid INTEGER,
  parent_process_id TEXT,
  display_name TEXT,
  role TEXT NOT NULL DEFAULT 'worker',
  status TEXT NOT NULL DEFAULT 'registered'
    CHECK(status IN ('registered', 'idle', 'available', 'running', 'waiting', 'blocked', 'paused', 'completed', 'stale', 'offline', 'exiting')),
  wizard_enabled INTEGER NOT NULL DEFAULT 0,
  habit_enabled INTEGER NOT NULL DEFAULT 0,
  habit_mode TEXT,
  supervisor_enabled INTEGER NOT NULL DEFAULT 0,
  cwd TEXT,
  implementation_root TEXT,
  task_context_root TEXT NOT NULL,
  context_root TEXT,
  artifact_root TEXT,
  knowledge_root TEXT,
  current_task_no TEXT,
  current_queue_id TEXT,
  current_run_id TEXT,
  progress_percent INTEGER,
  progress_text TEXT,
  current_progress TEXT,
  started_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL,
  heartbeat_interval_seconds INTEGER NOT NULL DEFAULT 30,
  stale_after_seconds INTEGER NOT NULL DEFAULT 120,
  capabilities_json TEXT NOT NULL DEFAULT '{}',
  runtime_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(parent_process_id) REFERENCES codex_processes(process_id)
);

CREATE INDEX IF NOT EXISTS idx_codex_processes_status
ON codex_processes(status);

CREATE INDEX IF NOT EXISTS idx_codex_processes_last_seen
ON codex_processes(last_seen_at);

CREATE INDEX IF NOT EXISTS idx_codex_processes_task
ON codex_processes(current_task_no, current_queue_id);

CREATE TABLE IF NOT EXISTS process_env_snapshots (
  snapshot_id TEXT PRIMARY KEY,
  process_id TEXT NOT NULL,
  task_context_root TEXT NOT NULL,
  implementation_root TEXT,
  context_root TEXT,
  artifact_root TEXT,
  knowledge_root TEXT,
  codex_home TEXT,
  platform TEXT,
  python_version TEXT,
  node_version TEXT,
  git_branch TEXT,
  git_head TEXT,
  model_hint TEXT,
  profile_name TEXT,
  env_redacted_json TEXT NOT NULL DEFAULT '{}',
  root_sources_json TEXT NOT NULL DEFAULT '{}',
  root_scopes_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  FOREIGN KEY(process_id) REFERENCES codex_processes(process_id)
);

CREATE INDEX IF NOT EXISTS idx_process_env_snapshots_process
ON process_env_snapshots(process_id, created_at);

CREATE TABLE IF NOT EXISTS habit_runs (
  habit_run_id TEXT PRIMARY KEY,
  process_id TEXT NOT NULL,
  task_no TEXT,
  run_id TEXT,
  mode TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'activating',
  agent_floor INTEGER NOT NULL,
  baseline_target_agent_count INTEGER NOT NULL DEFAULT 0,
  desired_target_agent_count INTEGER NOT NULL DEFAULT 0,
  effective_target_agent_count INTEGER NOT NULL DEFAULT 0,
  task_agent_ceiling INTEGER,
  adaptive_concurrency_enabled INTEGER NOT NULL DEFAULT 1,
  concurrency_plan_json TEXT NOT NULL DEFAULT '{}',
  concurrency_state_json TEXT NOT NULL DEFAULT '{}',
  current_active_agent_count INTEGER NOT NULL DEFAULT 0,
  peak_active_agent_count INTEGER NOT NULL DEFAULT 0,
  scale_up_event_count INTEGER NOT NULL DEFAULT 0,
  scale_down_event_count INTEGER NOT NULL DEFAULT 0,
  count_floor_status TEXT NOT NULL DEFAULT 'pending',
  evidence_gate_status TEXT NOT NULL DEFAULT 'pending',
  spawned_agent_count INTEGER NOT NULL DEFAULT 0,
  agent_spawn_status TEXT NOT NULL DEFAULT 'pending',
  agent_cleanup_status TEXT,
  agent_inventory_status TEXT,
  inventory_source TEXT,
  current_run_agent_ids_json TEXT NOT NULL DEFAULT '[]',
  stale_managed_agent_ids_json TEXT NOT NULL DEFAULT '[]',
  remaining_current_run_agent_ids_json TEXT NOT NULL DEFAULT '[]',
  cleanup_blockers_json TEXT NOT NULL DEFAULT '[]',
  started_at TEXT NOT NULL,
  ended_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  real_parallel_required INTEGER NOT NULL DEFAULT 0,
  delegation_mode TEXT NOT NULL DEFAULT 'single_agent_fallback'
    CHECK(delegation_mode IN ('single_agent_fallback', 'parallel_independent')),
  delegation_status TEXT NOT NULL DEFAULT 'allowed'
    CHECK(delegation_status IN ('allowed', 'blocked')),
  FOREIGN KEY(process_id) REFERENCES codex_processes(process_id)
);

CREATE INDEX IF NOT EXISTS idx_habit_runs_process
ON habit_runs(process_id, started_at);

CREATE INDEX IF NOT EXISTS idx_habit_runs_task
ON habit_runs(task_no, run_id);

CREATE TABLE IF NOT EXISTS habit_agents (
  habit_agent_id TEXT PRIMARY KEY,
  habit_run_id TEXT NOT NULL,
  process_id TEXT,
  runtime_agent_id TEXT,
  spawn_call_id TEXT,
  work_unit_id TEXT,
  scope TEXT,
  scope_key TEXT,
  parallel_group TEXT,
  resource_class TEXT
    CHECK(resource_class IS NULL OR resource_class IN ('control', 'handoff', 'integration', 'readonly', 'release', 'review', 'verification', 'write_candidate')),
  candidate_id TEXT,
  worktree_id TEXT,
  dedupe_key TEXT,
  role TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'spawned',
  one_line_result TEXT,
  started_at TEXT,
  ended_at TEXT,
  evidence_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  assignment_id TEXT,
  owned_paths_json TEXT NOT NULL DEFAULT '[]',
  dependencies_json TEXT NOT NULL DEFAULT '[]',
  acceptance_json TEXT NOT NULL DEFAULT '[]',
  integration_owner TEXT,
  result_reference TEXT,
  FOREIGN KEY(habit_run_id) REFERENCES habit_runs(habit_run_id),
  FOREIGN KEY(process_id) REFERENCES codex_processes(process_id)
);

CREATE INDEX IF NOT EXISTS idx_habit_agents_run
ON habit_agents(habit_run_id);

CREATE INDEX IF NOT EXISTS idx_habit_agents_process
ON habit_agents(process_id);

CREATE INDEX IF NOT EXISTS idx_habit_agents_work_unit
ON habit_agents(habit_run_id, work_unit_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_habit_agents_assignment
ON habit_agents(habit_run_id, assignment_id)
WHERE assignment_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_habit_agents_scope_key
ON habit_agents(habit_run_id, scope_key, status);

CREATE INDEX IF NOT EXISTS idx_habit_agents_write_worktree
ON habit_agents(habit_run_id, resource_class, worktree_id, status);

CREATE TABLE IF NOT EXISTS task_queue (
  queue_id TEXT PRIMARY KEY,
  queue_scope TEXT NOT NULL DEFAULT 'global',
  task_no TEXT,
  parent_queue_id TEXT,
  title TEXT NOT NULL,
  description TEXT NOT NULL,
  priority INTEGER NOT NULL DEFAULT 50,
  source TEXT NOT NULL DEFAULT 'codexmgr',
  source_rank INTEGER NOT NULL DEFAULT 10,
  created_by_process_id TEXT,
  created_by_user TEXT,
  target_process_id TEXT,
  target_role TEXT,
  target_habit_mode TEXT,
  status TEXT NOT NULL DEFAULT 'queued'
    CHECK(status IN ('queued', 'reserved', 'running', 'done', 'blocked', 'skipped', 'cancelled')),
  reserved_by_process_id TEXT,
  reserved_at TEXT,
  lease_expires_at TEXT,
  started_at TEXT,
  completed_at TEXT,
  run_id TEXT,
  result_id TEXT,
  allowed_paths_json TEXT NOT NULL DEFAULT '[]',
  no_touch_paths_json TEXT NOT NULL DEFAULT '[]',
  acceptance_json TEXT NOT NULL DEFAULT '[]',
  payload_json TEXT NOT NULL DEFAULT '{}',
  status_reason TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(parent_queue_id) REFERENCES task_queue(queue_id),
  FOREIGN KEY(created_by_process_id) REFERENCES codex_processes(process_id),
  FOREIGN KEY(target_process_id) REFERENCES codex_processes(process_id),
  FOREIGN KEY(reserved_by_process_id) REFERENCES codex_processes(process_id)
);

CREATE INDEX IF NOT EXISTS idx_task_queue_status
ON task_queue(status, source_rank, priority, created_at);

CREATE INDEX IF NOT EXISTS idx_task_queue_target_process
ON task_queue(target_process_id, status);

CREATE INDEX IF NOT EXISTS idx_task_queue_task_no
ON task_queue(task_no, status);

CREATE TABLE IF NOT EXISTS task_leases (
  lease_id TEXT PRIMARY KEY,
  queue_id TEXT NOT NULL,
  process_id TEXT NOT NULL,
  lease_status TEXT NOT NULL DEFAULT 'active',
  acquired_at TEXT NOT NULL,
  expires_at TEXT,
  released_at TEXT,
  release_reason TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(queue_id) REFERENCES task_queue(queue_id),
  FOREIGN KEY(process_id) REFERENCES codex_processes(process_id)
);

CREATE INDEX IF NOT EXISTS idx_task_leases_queue
ON task_leases(queue_id, lease_status);

CREATE INDEX IF NOT EXISTS idx_task_leases_process
ON task_leases(process_id, lease_status);

CREATE INDEX IF NOT EXISTS idx_task_leases_expiry
ON task_leases(lease_status, expires_at);

CREATE TABLE IF NOT EXISTS task_progress_events (
  progress_id TEXT PRIMARY KEY,
  process_id TEXT NOT NULL,
  queue_id TEXT,
  task_no TEXT,
  run_id TEXT,
  habit_run_id TEXT,
  stage TEXT,
  progress_percent INTEGER,
  task_progress TEXT,
  current_progress TEXT,
  blocker_text TEXT,
  details_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  FOREIGN KEY(process_id) REFERENCES codex_processes(process_id),
  FOREIGN KEY(queue_id) REFERENCES task_queue(queue_id),
  FOREIGN KEY(habit_run_id) REFERENCES habit_runs(habit_run_id)
);

CREATE INDEX IF NOT EXISTS idx_task_progress_events_process
ON task_progress_events(process_id, created_at);

CREATE INDEX IF NOT EXISTS idx_task_progress_events_queue
ON task_progress_events(queue_id, created_at);

CREATE INDEX IF NOT EXISTS idx_task_progress_events_task
ON task_progress_events(task_no, run_id, created_at);

CREATE TABLE IF NOT EXISTS task_results (
  result_id TEXT PRIMARY KEY,
  queue_id TEXT,
  process_id TEXT NOT NULL,
  task_no TEXT,
  run_id TEXT,
  outcome TEXT NOT NULL
    CHECK(outcome IN ('done', 'partial', 'blocked', 'failed', 'cancelled', 'unverified')),
  title TEXT NOT NULL,
  summary TEXT NOT NULL,
  completion_decision TEXT,
  verification_status TEXT,
  review_status TEXT,
  context_links_json TEXT NOT NULL DEFAULT '{}',
  artifact_links_json TEXT NOT NULL DEFAULT '{}',
  evidence_json TEXT NOT NULL DEFAULT '{}',
  metrics_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  completed_at TEXT NOT NULL,
  FOREIGN KEY(queue_id) REFERENCES task_queue(queue_id),
  FOREIGN KEY(process_id) REFERENCES codex_processes(process_id)
);

CREATE INDEX IF NOT EXISTS idx_task_results_queue
ON task_results(queue_id);

CREATE INDEX IF NOT EXISTS idx_task_results_task
ON task_results(task_no, run_id);

CREATE TABLE IF NOT EXISTS process_control_commands (
  command_id TEXT PRIMARY KEY,
  target_process_id TEXT,
  target_role TEXT,
  command_type TEXT NOT NULL
    CHECK(command_type IN ('request_status', 'pause_after_checkpoint', 'resume_queue_polling', 'cancel_queue_item', 'mark_blocked', 'mark_unblocked', 'broadcast_note', 'shutdown_after_task')),
  command_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'queued'
    CHECK(status IN ('queued', 'acked', 'done', 'blocked', 'cancelled')),
  created_by TEXT NOT NULL DEFAULT 'codexmgr',
  acked_by_process_id TEXT,
  acked_at TEXT,
  completed_at TEXT,
  result_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(target_process_id) REFERENCES codex_processes(process_id),
  FOREIGN KEY(acked_by_process_id) REFERENCES codex_processes(process_id)
);

CREATE INDEX IF NOT EXISTS idx_process_control_commands_target
ON process_control_commands(target_process_id, status, created_at);

CREATE INDEX IF NOT EXISTS idx_process_control_commands_status
ON process_control_commands(status, created_at);

CREATE TABLE IF NOT EXISTS runtime_events (
  event_id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_type TEXT NOT NULL,
  process_id TEXT,
  queue_id TEXT,
  task_no TEXT,
  run_id TEXT,
  severity TEXT NOT NULL DEFAULT 'info',
  message TEXT,
  body_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  FOREIGN KEY(process_id) REFERENCES codex_processes(process_id),
  FOREIGN KEY(queue_id) REFERENCES task_queue(queue_id)
);

CREATE INDEX IF NOT EXISTS idx_runtime_events_created
ON runtime_events(created_at);

CREATE INDEX IF NOT EXISTS idx_runtime_events_process
ON runtime_events(process_id, created_at);

CREATE INDEX IF NOT EXISTS idx_runtime_events_task
ON runtime_events(task_no, run_id, created_at);

CREATE TABLE IF NOT EXISTS manager_settings (
  key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
