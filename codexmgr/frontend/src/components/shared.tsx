import type { ReactNode } from 'react';
import { Clock3 } from 'lucide-react';
import { cn } from '../lib/utils';
import { statusTone } from './domain';

export function Metric({ label, value, tone }: { label: string; value: number | string; tone: string }) {
  return (
    <div className={cn('metric-card', `tone-${tone}`)}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel">
      <h3>{title}</h3>
      {children}
    </section>
  );
}

export function Badge({ value }: { value: string }) {
  return <span className={cn('badge', `tone-${statusTone(value)}`)}>{value}</span>;
}

export function Progress({ value, label }: { value: number | null; label: string }) {
  const bounded = value == null ? 0 : Math.max(0, Math.min(100, value));
  return (
    <div className="progress-block">
      <div className="progress-track"><span style={{ width: `${bounded}%` }} /></div>
      <small>{value == null ? '-' : `${bounded}%`} {label}</small>
    </div>
  );
}

export function KeyValues({ items }: { items: Array<[string, string]> }) {
  return (
    <dl className="key-values">
      {items.map(([key, value]) => (
        <div key={key}>
          <dt>{key}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function EmptyText({ text }: { text: string }) {
  return (
    <div className="empty-text">
      <Clock3 size={16} />
      {text}
    </div>
  );
}
