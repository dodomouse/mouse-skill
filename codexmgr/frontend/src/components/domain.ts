import type { HabitIdentityItem, HabitRun, ProcessItem, ResultItem, TaskItem } from '../api/types';
import { TASK_STATUSES } from '../api/types';
import { compactId, parseJsonList } from '../lib/utils';

export function isEnabled(value: number | boolean | null | undefined): boolean {
  return value === true || value === 1;
}

export function processName(process: ProcessItem | undefined): string {
  if (!process) return '-';
  return process.display_name || process.process_no || compactId(process.process_id);
}

export function processSubtitle(process: ProcessItem): string {
  const parts = [process.process_no, process.role, habitLabel(process)].filter(Boolean);
  return parts.join(' / ') || compactId(process.process_id);
}

export function profileFromMode(mode?: string | null): string {
  const value = String(mode || '').trim().toLowerCase().replace(/^\$/, '');
  if (['lite', 'full', 'ultra'].includes(value)) return value;
  if (value === 'wuyong-habit-lite') return 'lite';
  if (value === 'wuyong-habit-full') return 'full';
  if (value === 'wuyong-habit-ultra') return 'ultra';
  return '';
}

export function habitLabel(item?: HabitIdentityItem | null, plan: Record<string, unknown> = {}): string {
  if (!item) return '';
  const profile = String(item.habit_profile || item.target_habit_profile || plan.habit_profile || profileFromMode(item.habit_mode || item.mode || item.target_habit_mode) || '').trim();
  if (!profile) return String(item.habit_mode || item.mode || item.target_habit_mode || '');
  const skill = String(item.canonical_habit_skill || item.target_canonical_habit_skill || plan.canonical_habit_skill || 'wuyong-habit');
  const status = String(item.habit_identity_status || item.target_habit_identity_status || '');
  const legacy = status.startsWith('legacy') || item.legacy_alias_used;
  return `${skill} / ${profile}${legacy ? ' · legacy' : ''}`;
}

export function statusTone(status?: string | null): string {
  if (['done', 'completed', 'available', 'idle', 'pass'].includes(status || '')) return 'green';
  if (['running', 'reserved', 'queued', 'waiting', 'acked'].includes(status || '')) return 'blue';
  if (['blocked', 'failed', 'stale', 'unverified', 'partial'].includes(status || '')) return 'amber';
  if (['cancelled', 'offline', 'exiting'].includes(status || '')) return 'red';
  return 'muted';
}

export function parentName(process: ProcessItem, processes: ProcessItem[]): string {
  if (!process.parent_process_id) return '-';
  const parent = processes.find((item) => item.process_id === process.parent_process_id);
  return parent ? processName(parent) : compactId(process.parent_process_id);
}

export function taskForProcess(process: ProcessItem, tasks: TaskItem[]): TaskItem | undefined {
  if (process.current_queue_id) {
    const exact = tasks.find((task) => task.queue_id === process.current_queue_id);
    if (exact) return exact;
  }
  return tasks.find((task) => {
    if (!['reserved', 'running'].includes(task.status || '')) return false;
    return task.reserved_by_process_id === process.process_id || task.target_process_id === process.process_id;
  });
}

export function resultForTask(task: TaskItem | undefined, results: ResultItem[]): ResultItem | undefined {
  if (!task) return undefined;
  if (task.result_id) {
    return results.find((result) => result.result_id === task.result_id);
  }
  if (task.status !== 'done') return undefined;
  const candidates = results.filter((result) => result.queue_id === task.queue_id);
  const sameRun = task.run_id ? candidates.filter((result) => result.run_id === task.run_id) : [];
  const pool = sameRun.length ? sameRun : candidates;
  return pool.sort((left, right) => {
    const leftTime = left.completed_at || left.created_at || '';
    const rightTime = right.completed_at || right.created_at || '';
    return String(rightTime).localeCompare(String(leftTime));
  })[0];
}

export function relatedTasksForProcess(process: ProcessItem, tasks: TaskItem[]): TaskItem[] {
  return tasks
    .filter((task) => {
      if (task.target_process_id === process.process_id) return true;
      if (task.reserved_by_process_id === process.process_id) return true;
      if (process.current_queue_id && task.queue_id === process.current_queue_id) return true;
      if (!task.target_process_id && task.target_role && task.target_role === process.role) return true;
      return false;
    })
    .sort((left, right) => {
      const statusRank = TASK_STATUSES.indexOf(left.status || '') - TASK_STATUSES.indexOf(right.status || '');
      if (statusRank !== 0) return statusRank;
      return String(right.created_at || '').localeCompare(String(left.created_at || ''));
    });
}

export function acceptanceLines(task: TaskItem): string[] {
  const parsed = parseJsonList(task.acceptance_json);
  if (parsed.length) return parsed;
  return [];
}

export function concurrencyPlan(run: HabitRun | undefined): Record<string, unknown> {
  return (run?.concurrency_plan_json && typeof run.concurrency_plan_json === 'object') ? run.concurrency_plan_json : {};
}

export function latestHabitRuns(runs: HabitRun[]): HabitRun[] {
  return [...runs].sort((left, right) => String(right.started_at || '').localeCompare(String(left.started_at || '')));
}

export function latestHabitRunForProcess(process: ProcessItem, runs: HabitRun[]): HabitRun | undefined {
  return latestHabitRuns(runs).find((run) => run.process_id === process.process_id);
}

export function planNumber(plan: Record<string, unknown>, key: string): number | null {
  const value = plan[key];
  return typeof value === 'number' ? value : null;
}

export function planText(plan: Record<string, unknown>, key: string): string {
  const value = plan[key];
  if (value === null || value === undefined || value === '') return '-';
  return String(value);
}

export function planBooleanText(plan: Record<string, unknown>, key: string): string {
  if (!Object.prototype.hasOwnProperty.call(plan, key)) return 'unknown';
  const value = plan[key];
  if (value === null || value === undefined || value === '') return 'unknown';
  if (value === true || value === 1 || value === 'true') return 'true';
  if (value === false || value === 0 || value === 'false') return 'false';
  return String(value);
}

export function planCollectionCount(plan: Record<string, unknown>, key: string): string {
  const value = plan[key];
  if (Array.isArray(value)) return String(value.length);
  if (value && typeof value === 'object') return String(Object.keys(value as Record<string, unknown>).length);
  return '-';
}

export function resourceSlot(plan: Record<string, unknown>, key: string): string {
  const slots = plan.resource_slots;
  if (!slots || typeof slots !== 'object') return '-';
  const value = (slots as Record<string, unknown>)[key];
  return value === null || value === undefined || value === '' ? '-' : String(value);
}
