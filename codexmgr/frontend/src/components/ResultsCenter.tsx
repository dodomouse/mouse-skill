import type { ProcessItem, ResultItem, TaskItem } from '../api/types';
import { cn, compactId, formatDateTime } from '../lib/utils';
import { processName } from './domain';
import { Badge, EmptyText } from './shared';

export function ResultsCenter({ results, tasks, processes }: { results: ResultItem[]; tasks: TaskItem[]; processes: ProcessItem[] }) {
  return (
    <div className="result-grid">
      {results.map((result) => {
        const task = tasks.find((item) => item.queue_id === result.queue_id || item.result_id === result.result_id);
        const process = processes.find((item) => item.process_id === result.process_id);
        const complete = result.outcome === 'done' && result.completion_decision === 'completed';
        return (
          <article className={cn('result-card', !complete && 'attention')} key={result.result_id}>
            <div className="result-head">
              <div>
                <strong>{result.title || task?.title || compactId(result.result_id)}</strong>
                <span>{processName(process)} · {formatDateTime(result.completed_at)}</span>
              </div>
              <Badge value={result.outcome || 'unverified'} />
            </div>
            {task && (
              <div className="task-source">
                <small>任务内容</small>
                <p>{task.description || task.title}</p>
              </div>
            )}
            <p>{result.summary || '无 summary'}</p>
            <div className="badge-line">
              <Badge value={result.verification_status || 'not_run'} />
              <Badge value={result.completion_decision || 'unverified'} />
              {result.review_status && <Badge value={result.review_status} />}
            </div>
            {!complete && <p className="warning-text">该结果不是 completed/pass，前端不会把 partial / blocked / unverified 显示成通过。</p>}
          </article>
        );
      })}
      {!results.length && <EmptyText text="暂无任务结果" />}
    </div>
  );
}
