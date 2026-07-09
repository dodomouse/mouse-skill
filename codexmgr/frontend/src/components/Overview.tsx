import type { CodexMgrMetrics, HabitRun, ProcessItem, ResultItem, RuntimeEvent, TaskItem } from '../api/types';
import { compactId, formatDateTime } from '../lib/utils';
import {
  concurrencyPlan,
  habitLabel,
  latestHabitRunForProcess,
  latestHabitRuns,
  planBooleanText,
  planCollectionCount,
  planNumber,
  planText,
  processName,
  processSubtitle,
  resourceSlot,
} from './domain';
import { Badge, EmptyText, Metric, Panel } from './shared';

export function Overview({
  metrics,
  events,
  processes,
  tasks,
  results,
  habitRuns,
  lastLoadedAt,
}: {
  metrics: CodexMgrMetrics;
  events: RuntimeEvent[];
  processes: ProcessItem[];
  tasks: TaskItem[];
  results: ResultItem[];
  habitRuns: HabitRun[];
  lastLoadedAt: string;
}) {
  const latestEvents = [...events].sort((left, right) => (right.event_id || 0) - (left.event_id || 0)).slice(0, 10);
  const latestProcesses = processes.slice(0, 5);
  const latestTasks = tasks.slice(0, 6);
  const latestHabit = latestHabitRuns(habitRuns).slice(0, 4);
  return (
    <div className="view-stack">
      <div className="metric-grid">
        <Metric label="活跃进程" value={metrics.active} tone="blue" />
        <Metric label="Wizard 进程" value={metrics.wizard} tone="green" />
        <Metric label="habit lite / full / ultra" value={`${metrics.lite} / ${metrics.full} / ${metrics.ultra}`} tone="amber" />
        <Metric label="运行中任务" value={metrics.runningTasks} tone="blue" />
        <Metric label="阻塞任务" value={metrics.blockedTasks} tone={metrics.blockedTasks ? 'red' : 'green'} />
        <Metric label="任务结果" value={results.length} tone="muted" />
      </div>
      <Panel title="Habit 并发状态">
        <div className="habit-run-grid">
          {latestHabit.map((run) => (
            <HabitRunCard key={run.habit_run_id} run={run} process={processes.find((item) => item.process_id === run.process_id)} />
          ))}
          {!latestHabit.length && <EmptyText text="暂无 habit run metadata" />}
        </div>
      </Panel>
      <div className="section-grid">
        <Panel title="最近进程">
          <div className="compact-list">
            {latestProcesses.map((process) => (
              <div className="compact-row" key={process.process_id}>
                <div>
                  <strong>{processName(process)}</strong>
                  <span>{processSubtitle(process)} · habit {latestHabitRunForProcess(process, habitRuns)?.agent_spawn_status || 'none'}</span>
                </div>
                <Badge value={process.status || 'registered'} />
              </div>
            ))}
            {!latestProcesses.length && <EmptyText text="暂无已注册 Codex 进程" />}
          </div>
        </Panel>
        <Panel title="最近任务">
          <div className="compact-list">
            {latestTasks.map((task) => (
              <div className="compact-row" key={task.queue_id}>
                <div>
                  <strong>{task.title || compactId(task.queue_id)}</strong>
                  <span>{task.description || task.task_no || compactId(task.queue_id)}</span>
                </div>
                <Badge value={task.status || 'queued'} />
              </div>
            ))}
            {!latestTasks.length && <EmptyText text="暂无队列任务" />}
          </div>
        </Panel>
      </div>
      <Panel title="运行事件">
        <div className="event-list">
          {latestEvents.map((event) => (
            <div className="event-row" key={event.event_id}>
              <Badge value={event.severity || 'info'} />
              <strong>{event.event_type || '-'}</strong>
              <span>{event.message || event.task_no || event.queue_id || '-'}</span>
              <time>{formatDateTime(event.created_at)}</time>
            </div>
          ))}
          {!latestEvents.length && <EmptyText text="暂无运行事件" />}
        </div>
      </Panel>
      <p className="footnote">上次刷新：{lastLoadedAt || '-'}。页面只展示 metadata、summary 和 artifact links，不展示 raw logs 或 transcript overlay。</p>
    </div>
  );
}

function HabitRunCard({ run, process }: { run: HabitRun; process: ProcessItem | undefined }) {
  const plan = concurrencyPlan(run);
  const conflictSummary = plan.conflict_summary && typeof plan.conflict_summary === 'object' ? plan.conflict_summary as Record<string, unknown> : {};
  const serialized = Array.isArray(plan.serialized_groups) ? plan.serialized_groups.length : Number(conflictSummary.serialized_conflict_count || 0);
  return (
    <article className="habit-run-card">
      <div className="card-heading">
        <div>
          <strong>{habitLabel(run, plan) || habitLabel(process) || '-'}</strong>
          <span>{processName(process)} · {run.status || 'activating'}</span>
        </div>
        <Badge value={run.agent_spawn_status || 'pending'} />
      </div>
      <dl className="habit-metrics">
        <div><dt>Floor</dt><dd>{run.agent_floor ?? '-'}</dd></div>
        <div><dt>Baseline</dt><dd>{run.baseline_target_agent_count ?? '-'}</dd></div>
        <div><dt>Desired</dt><dd>{run.desired_target_agent_count ?? '-'}</dd></div>
        <div><dt>Effective</dt><dd>{run.effective_target_agent_count ?? '-'}</dd></div>
        <div><dt>Active Agents</dt><dd>{run.current_active_agent_count ?? run.spawned_agent_count ?? 0}</dd></div>
        <div><dt>Ready Queue</dt><dd>{planNumber(plan, 'ready_work_unit_count') ?? '-'}</dd></div>
        <div><dt>Materialized Units</dt><dd>{planCollectionCount(plan, 'materialized_ready_work_units')}</dd></div>
        <div><dt>Serialization Waves</dt><dd>{planCollectionCount(plan, 'serialization_waves')}</dd></div>
        <div><dt>Runnable Now</dt><dd>{planCollectionCount(plan, 'runnable_now')}</dd></div>
        <div><dt>Deferred Units</dt><dd>{planCollectionCount(plan, 'deferred_work_units')}</dd></div>
        <div><dt>Runnable Width</dt><dd>{planText(plan, 'runnable_width')}</dd></div>
        <div><dt>Runtime Slots</dt><dd>{plan.available_runtime_slots === null ? 'unknown' : planText(plan, 'available_runtime_slots')}</dd></div>
        <div><dt>Task Ceiling</dt><dd>{run.task_agent_ceiling ?? 'null'}</dd></div>
        <div><dt>No Static Cap</dt><dd>{planBooleanText(plan, 'no_static_agent_ceiling')}</dd></div>
        <div><dt>Scale Decision</dt><dd>{planText(plan, 'scale_decision')}</dd></div>
        <div><dt>Blocked By Conflict</dt><dd>{serialized ? String(serialized) : '0'}</dd></div>
        <div><dt>Candidate Slots</dt><dd>{resourceSlot(plan, 'candidate_parallelism')}</dd></div>
        <div><dt>Verification Slots</dt><dd>{resourceSlot(plan, 'verification_parallelism')}</dd></div>
        <div><dt>Estimated Bottleneck</dt><dd>{planText(plan, 'estimated_bottleneck')}</dd></div>
        <div><dt>Peak Active Agents</dt><dd>{run.peak_active_agent_count ?? '-'}</dd></div>
      </dl>
    </article>
  );
}
