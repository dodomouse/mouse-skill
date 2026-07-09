import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  getEvents,
  getHabitRuns,
  getHealth,
  getProcesses,
  getResults,
  getSettings,
  getTasks,
} from '../api/client';
import { maxRuntimeEventId, mergeRuntimeEvents } from '../api/events';
import type {
  CodexMgrMetrics,
  HabitRun,
  HealthData,
  ProcessItem,
  ResultItem,
  RuntimeEvent,
  SettingsData,
  TaskItem,
} from '../api/types';
import { isEnabled, profileFromMode } from '../components/domain';

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

export function useCodexMgrData() {
  const [health, setHealth] = useState<HealthData | null>(null);
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [processes, setProcesses] = useState<ProcessItem[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [results, setResults] = useState<ResultItem[]>([]);
  const [events, setEvents] = useState<RuntimeEvent[]>([]);
  const [habitRuns, setHabitRuns] = useState<HabitRun[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [lastLoadedAt, setLastLoadedAt] = useState('');
  const requestIdRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const eventSinceIdRef = useRef(0);

  const loadAll = useCallback(async () => {
    const requestId = requestIdRef.current + 1;
    requestIdRef.current = requestId;
    abortRef.current?.abort();

    const controller = new AbortController();
    abortRef.current = controller;
    const sinceId = eventSinceIdRef.current;
    setBusy(true);
    setError('');

    try {
      const [healthData, settingsData, processData, taskData, resultData, eventData, habitRunData] = await Promise.all([
        getHealth(controller.signal),
        getSettings(controller.signal),
        getProcesses(controller.signal),
        getTasks(controller.signal),
        getResults(controller.signal),
        getEvents(sinceId, controller.signal),
        getHabitRuns(controller.signal),
      ]);
      if (requestId !== requestIdRef.current || controller.signal.aborted) return;
      setHealth(healthData);
      setSettings(settingsData);
      setProcesses(processData.processes || []);
      setTasks(taskData.tasks || []);
      setResults(resultData.results || []);
      setEvents((current) => {
        const merged = mergeRuntimeEvents(sinceId > 0 ? current : [], eventData.events || []);
        eventSinceIdRef.current = maxRuntimeEventId(merged);
        return merged;
      });
      setHabitRuns(habitRunData.habit_runs || []);
      setLastLoadedAt(new Date().toLocaleTimeString('zh-CN', { hour12: false }));
    } catch (err) {
      if (isAbortError(err) || requestId !== requestIdRef.current) return;
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (requestId === requestIdRef.current) {
        setBusy(false);
        if (abortRef.current === controller) abortRef.current = null;
      }
    }
  }, []);

  useEffect(() => {
    void loadAll();
    const interval = window.setInterval(() => {
      void loadAll();
    }, 15000);
    return () => {
      window.clearInterval(interval);
      abortRef.current?.abort();
    };
  }, [loadAll]);

  const metrics = useMemo<CodexMgrMetrics>(() => {
    const active = processes.filter((item) => ['running', 'available', 'waiting'].includes(item.status || '')).length;
    return {
      active,
      idle: processes.filter((item) => item.status === 'idle').length,
      stale: processes.filter((item) => item.status === 'stale').length,
      offline: processes.filter((item) => item.status === 'offline').length,
      wizard: processes.filter((item) => isEnabled(item.wizard_enabled)).length,
      lite: processes.filter((item) => profileFromMode(item.habit_profile || item.habit_mode) === 'lite').length,
      full: processes.filter((item) => profileFromMode(item.habit_profile || item.habit_mode) === 'full').length,
      ultra: processes.filter((item) => profileFromMode(item.habit_profile || item.habit_mode) === 'ultra').length,
      runningTasks: tasks.filter((item) => item.status === 'running').length,
      blockedTasks: tasks.filter((item) => item.status === 'blocked').length,
    };
  }, [processes, tasks]);

  return {
    health,
    settings,
    processes,
    tasks,
    results,
    events,
    habitRuns,
    error,
    busy,
    lastLoadedAt,
    metrics,
    loadAll,
  };
}
