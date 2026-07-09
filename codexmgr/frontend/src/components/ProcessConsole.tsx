import { useMemo, useState } from 'react';
import { Filter, ListChecks, Network, Search } from 'lucide-react';
import { PROCESS_STATUSES } from '../api/types';
import type { ProcessItem, ResultItem, TaskItem } from '../api/types';
import { compactId, formatDateTime, includesLoose } from '../lib/utils';
import { habitLabel, parentName, processName, processSubtitle, resultForTask, taskForProcess } from './domain';
import { Badge, EmptyText, Progress } from './shared';

export function ProcessConsole({
  processes,
  tasks,
  results,
  onOpenQueue,
}: {
  processes: ProcessItem[];
  tasks: TaskItem[];
  results: ResultItem[];
  onOpenQueue: (process: ProcessItem) => void;
}) {
  const [query, setQuery] = useState('');
  const [parentFilter, setParentFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const parentOptions = useMemo(() => {
    return processes.filter((process) => processes.some((child) => child.parent_process_id === process.process_id));
  }, [processes]);
  const statusOptions = useMemo(() => {
    return Array.from(new Set([...PROCESS_STATUSES, ...processes.map((process) => process.status || '').filter(Boolean)]));
  }, [processes]);
  const filtered = processes.filter((process) => {
    const task = taskForProcess(process, tasks);
    const haystack = [
      process.display_name,
      process.process_no,
      process.role,
      process.habit_mode,
      habitLabel(process),
      process.status,
      parentName(process, processes),
      task?.title,
      task?.description,
      process.current_progress,
      process.progress_text,
    ]
      .filter(Boolean)
      .join(' ');
    const queryMatches = !query.trim() || includesLoose(haystack, query);
    const parentMatches =
      parentFilter === 'all' ||
      (parentFilter === '__root__' ? !process.parent_process_id : process.parent_process_id === parentFilter);
    const statusMatches = statusFilter === 'all' || process.status === statusFilter;
    return queryMatches && parentMatches && statusMatches;
  });

  return (
    <div className="view-stack">
      <div className="filter-bar process-filter-bar">
        <div className="search-box">
          <Search size={16} />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="按进程名、编号、角色、父进程或任务名模糊搜索" />
        </div>
        <div className="select-box">
          <Network size={16} />
          <select value={parentFilter} onChange={(event) => setParentFilter(event.target.value)}>
            <option value="all">全部父进程</option>
            <option value="__root__">无父进程</option>
            {parentOptions.map((process) => (
              <option value={process.process_id} key={process.process_id}>{processName(process)}</option>
            ))}
          </select>
        </div>
        <div className="select-box">
          <Filter size={16} />
          <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
            <option value="all">全部进程状态</option>
            {statusOptions.map((item) => (
              <option value={item} key={item}>{item}</option>
            ))}
          </select>
        </div>
      </div>
      <div className="process-header-row">
        <span>进程</span>
        <span>父进程</span>
        <span>状态</span>
        <span>当前任务</span>
        <span>任务状态</span>
        <span>进度</span>
        <span>最后心跳</span>
        <span>操作</span>
      </div>
      <div className="process-table">
        {filtered.map((process) => {
          const task = taskForProcess(process, tasks);
          const result = resultForTask(task, results);
          return (
            <article className="process-row" key={process.process_id}>
              <div className="process-main">
                <strong>{processName(process)}</strong>
                <span>{processSubtitle(process)}</span>
                <small>{compactId(process.process_id)}</small>
              </div>
              <span>{parentName(process, processes)}</span>
              <Badge value={process.status || 'registered'} />
              <div className="task-title-cell">
                <strong>{task?.title || process.current_task_no || '-'}</strong>
                <span>{task?.description || process.current_progress || '-'}</span>
              </div>
              <div>
                <Badge value={task?.status || (process.current_queue_id ? 'unknown' : 'idle')} />
                {result && <small className="muted-line">{result.outcome} / {result.completion_decision || '-'}</small>}
              </div>
              <Progress value={process.progress_percent ?? null} label={process.current_progress || process.progress_text || ''} />
              <span>{formatDateTime(process.last_seen_at)}</span>
              <button className="ghost-button" onClick={() => onOpenQueue(process)}>
                <ListChecks size={15} />
                队列
              </button>
            </article>
          );
        })}
        {!filtered.length && <EmptyText text="没有匹配的 Codex 进程" />}
      </div>
    </div>
  );
}
