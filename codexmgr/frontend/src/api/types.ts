export const TASK_STATUSES = ['queued', 'reserved', 'running', 'done', 'blocked', 'skipped', 'cancelled'];
export const PROCESS_STATUSES = ['registered', 'idle', 'available', 'running', 'waiting', 'blocked', 'paused', 'completed', 'stale', 'offline', 'exiting'];

export type TabKey = 'overview' | 'processes' | 'queue' | 'results' | 'settings';

export type ProcessItem = {
  process_id: string;
  process_no?: string | null;
  pid?: number | null;
  parent_process_id?: string | null;
  display_name?: string | null;
  role?: string | null;
  status?: string | null;
  wizard_enabled?: number | boolean | null;
  habit_enabled?: number | boolean | null;
  habit_mode?: string | null;
  canonical_habit_skill?: string | null;
  habit_profile?: string | null;
  habit_identity_status?: string | null;
  supervisor_enabled?: number | boolean | null;
  current_task_no?: string | null;
  current_queue_id?: string | null;
  current_run_id?: string | null;
  progress_percent?: number | null;
  progress_text?: string | null;
  current_progress?: string | null;
  started_at?: string | null;
  last_seen_at?: string | null;
  cwd?: string | null;
  implementation_root?: string | null;
};

export type TaskItem = {
  queue_id: string;
  queue_scope?: string | null;
  task_no?: string | null;
  title?: string | null;
  description?: string | null;
  priority?: number | null;
  source?: string | null;
  target_process_id?: string | null;
  target_role?: string | null;
  target_habit_mode?: string | null;
  target_canonical_habit_skill?: string | null;
  target_habit_profile?: string | null;
  target_habit_identity_status?: string | null;
  status?: string | null;
  reserved_by_process_id?: string | null;
  lease_expires_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  run_id?: string | null;
  result_id?: string | null;
  allowed_paths_json?: unknown;
  no_touch_paths_json?: unknown;
  acceptance_json?: unknown;
  payload_json?: unknown;
  status_reason?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
};

export type ResultItem = {
  result_id: string;
  queue_id?: string | null;
  process_id?: string | null;
  task_no?: string | null;
  run_id?: string | null;
  outcome?: string | null;
  title?: string | null;
  summary?: string | null;
  completion_decision?: string | null;
  verification_status?: string | null;
  review_status?: string | null;
  context_links_json?: unknown;
  artifact_links_json?: unknown;
  evidence_json?: unknown;
  metrics_json?: unknown;
  created_at?: string | null;
  completed_at?: string | null;
};

export type RuntimeEvent = {
  event_id: number;
  event_type?: string | null;
  process_id?: string | null;
  queue_id?: string | null;
  task_no?: string | null;
  run_id?: string | null;
  severity?: string | null;
  message?: string | null;
  created_at?: string | null;
};

export type HabitRun = {
  habit_run_id: string;
  process_id?: string | null;
  task_no?: string | null;
  run_id?: string | null;
  mode?: string | null;
  canonical_habit_skill?: string | null;
  habit_profile?: string | null;
  requested_skill?: string | null;
  legacy_alias_used?: boolean | null;
  habit_identity_status?: string | null;
  status?: string | null;
  /** @deprecated Database compatibility only; never a scheduling or admission rule. */
  agent_floor?: number | null;
  /** @deprecated Database compatibility only; never a scheduling target. */
  baseline_target_agent_count?: number | null;
  /** @deprecated Database compatibility only; never a scheduling target. */
  desired_target_agent_count?: number | null;
  /** @deprecated Database compatibility only; never a scheduling target. */
  effective_target_agent_count?: number | null;
  real_parallel_required?: number | boolean | null;
  delegation_mode?: 'single_agent_fallback' | 'parallel_independent' | null;
  delegation_status?: 'allowed' | 'blocked' | null;
  task_agent_ceiling?: number | null;
  adaptive_concurrency_enabled?: number | boolean | null;
  concurrency_plan_json?: Record<string, unknown> | null;
  current_active_agent_count?: number | null;
  spawned_agent_count?: number | null;
  agent_spawn_status?: string | null;
  /** @deprecated Database compatibility only; not a completion gate. */
  count_floor_status?: string | null;
  evidence_gate_status?: string | null;
  agent_cleanup_status?: string | null;
  peak_active_agent_count?: number | null;
  scale_up_event_count?: number | null;
  scale_down_event_count?: number | null;
  started_at?: string | null;
};

export type HabitIdentityItem = {
  habit_mode?: string | null;
  mode?: string | null;
  target_habit_mode?: string | null;
  canonical_habit_skill?: string | null;
  target_canonical_habit_skill?: string | null;
  habit_profile?: string | null;
  target_habit_profile?: string | null;
  habit_identity_status?: string | null;
  target_habit_identity_status?: string | null;
  legacy_alias_used?: boolean | null;
};

export type HealthData = {
  status?: string;
  host?: string;
  port?: number;
};

export type SettingsData = {
  status?: string;
  settings?: Record<string, unknown>;
  database?: Record<string, unknown>;
  wal?: Record<string, unknown>;
};

export type TaskForm = {
  title: string;
  description: string;
  priority: number;
  target_process_id: string;
  target_role: string;
  target_habit_mode: string;
  acceptance: string;
};

export type CodexMgrMetrics = {
  active: number;
  idle: number;
  stale: number;
  offline: number;
  wizard: number;
  lite: number;
  full: number;
  ultra: number;
  runningTasks: number;
  blockedTasks: number;
};

export type TaskAction = 'cancel' | 'requeue';

export type CreateTaskPayload = {
  title: string;
  description: string;
  priority: number;
  source: string;
  target_process_id: string | null;
  target_role: string | null;
  target_habit_mode: string | null;
  acceptance: string[];
};
