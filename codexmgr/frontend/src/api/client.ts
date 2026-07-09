import type {
  CreateTaskPayload,
  HabitRun,
  HealthData,
  ProcessItem,
  ResultItem,
  RuntimeEvent,
  SettingsData,
  TaskAction,
  TaskItem,
} from './types';

export const API_BASE = import.meta.env.VITE_CODEXMGR_API || window.location.origin;

type ApiOptions = RequestInit & {
};

export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const { headers, ...rest } = options;
  const requestHeaders = new Headers(headers || {});
  const method = String(rest.method || 'GET').toUpperCase();
  const hasBody = rest.body !== undefined && rest.body !== null;
  const shouldDefaultJsonContentType = hasBody || !['GET', 'HEAD'].includes(method);
  if (shouldDefaultJsonContentType && !requestHeaders.has('Content-Type')) requestHeaders.set('Content-Type', 'application/json');
  const response = await fetch(`${API_BASE}${path}`, { ...rest, headers: requestHeaders });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = body?.detail?.error || body?.error || `HTTP ${response.status}`;
    throw new Error(String(detail));
  }
  return body as T;
}

export function getHealth(signal?: AbortSignal): Promise<HealthData> {
  return api<HealthData>('/api/health', { signal });
}

export function getSettings(signal?: AbortSignal): Promise<SettingsData> {
  return api<SettingsData>('/api/settings', { signal });
}

export function getProcesses(signal?: AbortSignal): Promise<{ processes: ProcessItem[] }> {
  return api<{ processes: ProcessItem[] }>('/api/processes', { signal });
}

export function getTasks(signal?: AbortSignal): Promise<{ tasks: TaskItem[] }> {
  return api<{ tasks: TaskItem[] }>('/api/tasks', { signal });
}

export function getResults(signal?: AbortSignal): Promise<{ results: ResultItem[] }> {
  return api<{ results: ResultItem[] }>('/api/results', { signal });
}

export function getEvents(sinceId = 0, signal?: AbortSignal): Promise<{ events: RuntimeEvent[] }> {
  const path = sinceId > 0 ? `/api/events?since_id=${encodeURIComponent(String(sinceId))}` : '/api/events';
  return api<{ events: RuntimeEvent[] }>(path, { signal });
}

export function getHabitRuns(signal?: AbortSignal): Promise<{ habit_runs: HabitRun[] }> {
  return api<{ habit_runs: HabitRun[] }>('/api/habit-runs', { signal });
}

export function createTask(payload: CreateTaskPayload): Promise<{ status: string; queue_id: string }> {
  return api<{ status: string; queue_id: string }>('/api/tasks', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function runTaskAction(queueId: string, action: TaskAction): Promise<unknown> {
  return api(`/api/tasks/${queueId}/${action}`, {
    method: 'POST',
    body: JSON.stringify({ reason: action === 'cancel' ? 'cancelled from local manager UI' : 'requeued from local manager UI' }),
  });
}
