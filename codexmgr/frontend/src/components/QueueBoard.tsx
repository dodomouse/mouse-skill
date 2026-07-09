import { useState } from 'react';
import { Filter, Search } from 'lucide-react';
import { TASK_STATUSES } from '../api/types';
import type { ProcessItem, ResultItem, TaskItem } from '../api/types';
import { includesLoose } from '../lib/utils';
import { habitLabel, parentName, processName, processSubtitle, relatedTasksForProcess, resultForTask, taskForProcess } from './domain';
import { Badge, EmptyText } from './shared';

export function QueueBoard({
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
  const [status, setStatus] = useState('all');
  const filtered = processes.filter((process) => {
    const related = relatedTasksForProcess(process, tasks);
    const currentTask = taskForProcess(process, tasks);
    const haystack = [
      process.display_name,
      process.process_no,
      process.role,
      process.habit_mode,
      habitLabel(process),
      process.status,
      parentName(process, processes),
      currentTask?.title,
      currentTask?.status,
      currentTask?.description,
    ]
      .filter(Boolean)
      .join(' ');
    const queryMatches = !query.trim() || includesLoose(haystack, query);
    const statusMatches = status === 'all' || related.some((task) => task.status === status) || currentTask?.status === status;
    return queryMatches && statusMatches;
  });

  return (
    <div className="view-stack">
      <div className="filter-bar">
        <div className="search-box">
          <Search size={16} />
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="按进程名、编号、角色、父进程或任务名模糊搜索" />
        </div>
        <div className="select-box">
          <Filter size={16} />
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="all">全部状态</option>
            {TASK_STATUSES.map((item) => (
              <option value={item} key={item}>{item}</option>
            ))}
          </select>
        </div>
      </div>
      <div className="process-card-grid">
        {filtered.map((process) => {
          const related = relatedTasksForProcess(process, tasks);
          const currentTask = taskForProcess(process, tasks);
          const doneCount = related.filter((task) => task.status === 'done').length;
          const blockedCount = related.filter((task) => task.status === 'blocked').length;
          const result = resultForTask(currentTask, results);
          return (
            <button className="process-card" key={process.process_id} onClick={() => onOpenQueue(process)}>
              <div className="card-heading">
                <div>
                  <strong>{processName(process)}</strong>
                  <span>{processSubtitle(process)}</span>
                </div>
                <Badge value={process.status || 'registered'} />
              </div>
              <div className="mini-metrics">
                <span>任务 {related.length}</span>
                <span>完成 {doneCount}</span>
                <span>阻塞 {blockedCount}</span>
              </div>
              <div className="current-task-box">
                <small>当前任务</small>
                <strong>{currentTask?.title || process.current_task_no || '无运行任务'}</strong>
                <span>{currentTask?.status || result?.outcome || process.current_progress || '-'}</span>
              </div>
            </button>
          );
        })}
        {!filtered.length && <EmptyText text="没有匹配的 Codex 进程" />}
      </div>
    </div>
  );
}
