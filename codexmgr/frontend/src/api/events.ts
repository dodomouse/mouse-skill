import type { RuntimeEvent } from './types';

export const MAX_EVENTS = 500;

export function mergeRuntimeEvents(
  existing: RuntimeEvent[],
  incoming: RuntimeEvent[],
  maxEvents = MAX_EVENTS,
): RuntimeEvent[] {
  const limit = Math.max(0, maxEvents);
  if (limit === 0) return [];

  const byId = new Map<number, { event: RuntimeEvent; order: number }>();
  let order = 0;
  for (const event of existing) {
    const previous = byId.get(event.event_id);
    byId.set(event.event_id, { event, order: previous?.order ?? order++ });
  }
  for (const event of incoming) {
    const previous = byId.get(event.event_id);
    byId.set(event.event_id, { event, order: previous?.order ?? order++ });
  }
  return Array.from(byId.values())
    .sort((left, right) => {
      const idDiff = (left.event.event_id || 0) - (right.event.event_id || 0);
      return idDiff || left.order - right.order;
    })
    .slice(-limit)
    .map(({ event }) => event);
}

export function maxRuntimeEventId(events: RuntimeEvent[]): number {
  return events.reduce((max, event) => Math.max(max, Number(event.event_id || 0)), 0);
}
