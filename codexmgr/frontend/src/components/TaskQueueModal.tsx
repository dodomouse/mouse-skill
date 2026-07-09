import { useState } from 'react';
import type { FormEvent } from 'react';
import { Plus, RotateCcw, Trash2, X } from 'lucide-react';
import type { ProcessItem, ResultItem, TaskAction, TaskForm, TaskItem } from '../api/types';
import { createTask, runTaskAction } from '../api/client';
import { cn, compactId, formatDateTime } from '../lib/utils';
import { acceptanceLines, parentName, processName, processSubtitle, resultForTask } from './domain';
import { Badge, EmptyText } from './shared';

export function TaskQueueModal({
  process,
  processes,
  tasks,
  results,
  onClose,
  onReload,
}: {
  process: ProcessItem;
  processes: ProcessItem[];
  tasks: TaskItem[];
  results: ResultItem[];
  onClose: () => void;
  onReload: () => void;
}) {
  const [form, setForm] = useState<TaskForm>({
    title: '',
    description: '',
    priority: 50,
    target_process_id: process.process_id,
    target_role: '',
    target_habit_mode: process.habit_profile || process.habit_mode || '',
    acceptance: '',
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError('');
    const acceptance = form.acceptance
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean);
    try {
      await createTask({
        title: form.title,
        description: form.description,
        priority: Number(form.priority),
        source: 'codexmgr',
        target_process_id: form.target_process_id || null,
        target_role: form.target_role || null,
        target_habit_mode: form.target_habit_mode || null,
        acceptance,
      });
      setForm({
        title: '',
        description: '',
        priority: 50,
        target_process_id: process.process_id,
        target_role: '',
        target_habit_mode: process.habit_profile || process.habit_mode || '',
        acceptance: '',
      });
      onReload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function taskAction(queueId: string, action: TaskAction) {
    setBusy(true);
    setError('');
    try {
      await runTaskAction(queueId, action);
      onReload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <div className="queue-modal">
        <header className="modal-header">
          <div>
            <p className="eyebrow">任务队列</p>
            <h3>{processName(process)}</h3>
            <span>{processSubtitle(process)} · 父进程 {parentName(process, processes)}</span>
          </div>
          <button className="icon-button" onClick={onClose} aria-label="关闭">
            <X size={18} />
          </button>
        </header>
        {error && <div className="inline-error">{error}</div>}
        <div className="modal-grid">
          <form className="task-form" onSubmit={(event) => void submit(event)}>
            <h4>新增任务</h4>
            <label>
              任务名称（可选）
              <input value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} />
            </label>
            <label>
              任务内容
              <textarea required value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} />
            </label>
            <div className="form-row">
              <label>
                优先级
                <input type="number" min={0} max={100} value={form.priority} onChange={(event) => setForm({ ...form, priority: Number(event.target.value) })} />
              </label>
              <label>
                habit profile
                <select value={form.target_habit_mode} onChange={(event) => setForm({ ...form, target_habit_mode: event.target.value })}>
                  <option value="">不限</option>
                  <option value="lite">wuyong-habit / lite</option>
                  <option value="full">wuyong-habit / full</option>
                  <option value="ultra">wuyong-habit / ultra</option>
                </select>
              </label>
            </div>
            <div className="form-row">
              <label>
                目标进程
                <select value={form.target_process_id} onChange={(event) => setForm({ ...form, target_process_id: event.target.value })}>
                  <option value="">不指定进程</option>
                  {processes.map((item) => (
                    <option value={item.process_id} key={item.process_id}>{processName(item)}</option>
                  ))}
                </select>
              </label>
              <label>
                目标角色
                <input value={form.target_role} onChange={(event) => setForm({ ...form, target_role: event.target.value })} placeholder="worker / reviewer" />
              </label>
            </div>
            <label>
              验收条件
              <textarea value={form.acceptance} onChange={(event) => setForm({ ...form, acceptance: event.target.value })} placeholder="每行一条，写入 acceptance metadata" />
            </label>
            <button className="primary-button" disabled={busy || !form.description.trim()}>
              <Plus size={16} />
              添加任务
            </button>
          </form>
          <div className="modal-task-list">
            <h4>任务状态</h4>
            {tasks.map((task) => {
              const result = resultForTask(task, results);
              const acceptance = acceptanceLines(task);
              const isFinished = task.status === 'done' && Boolean(result);
              return (
                <article className={cn('task-card', isFinished && 'finished')} key={task.queue_id}>
                  <div className="task-card-head">
                    <div>
                      <strong>{task.title || compactId(task.queue_id)}</strong>
                      <span>{task.description || '-'}</span>
                    </div>
                    <Badge value={task.status || 'queued'} />
                  </div>
                  <dl className="task-meta">
                    <div><dt>queue</dt><dd>{compactId(task.queue_id)}</dd></div>
                    <div><dt>run</dt><dd>{compactId(task.run_id)}</dd></div>
                    <div><dt>priority</dt><dd>{task.priority ?? '-'}</dd></div>
                    <div><dt>lease</dt><dd>{formatDateTime(task.lease_expires_at)}</dd></div>
                  </dl>
                  {acceptance.length > 0 && (
                    <div className="acceptance-box">
                      {acceptance.map((line) => <span key={line}>{line}</span>)}
                    </div>
                  )}
                  {result && (
                    <div className="result-inline">
                      <div>
                        <Badge value={result.outcome || 'unverified'} />
                        <Badge value={result.verification_status || 'not_run'} />
                        <Badge value={result.completion_decision || 'unverified'} />
                      </div>
                      <p>{result.summary || '无 summary'}</p>
                    </div>
                  )}
                  <div className="task-actions">
                    {task.status !== 'cancelled' && task.status !== 'done' && (
                      <button className="danger-button" disabled={busy} onClick={() => void taskAction(task.queue_id, 'cancel')}>
                        <Trash2 size={15} />
                        删除/取消
                      </button>
                    )}
                    {['cancelled', 'blocked', 'skipped'].includes(task.status || '') && (
                      <button className="ghost-button" disabled={busy} onClick={() => void taskAction(task.queue_id, 'requeue')}>
                        <RotateCcw size={15} />
                        重新入队
                      </button>
                    )}
                  </div>
                </article>
              );
            })}
            {!tasks.length && <EmptyText text="该进程暂无相关队列任务" />}
          </div>
        </div>
      </div>
    </div>
  );
}
