import { CheckCircle2 } from 'lucide-react';
import { API_BASE } from '../api/client';
import type { HealthData, SettingsData } from '../api/types';
import { KeyValues, Panel } from './shared';

export function SettingsPanel({ health, settings }: { health: HealthData | null; settings: SettingsData | null }) {
  const settingValues = settings?.settings || {};
  const databaseValues = settings?.database || {};
  const walStatus = settingValues.wal_status ?? databaseValues.journal_mode ?? settings?.wal?.journal_mode ?? '-';
  const busyTimeout = settingValues.busy_timeout ?? databaseValues.busy_timeout ?? settings?.wal?.busy_timeout ?? '-';
  const foreignKeys = settingValues.foreign_keys ?? databaseValues.foreign_keys ?? settings?.wal?.foreign_keys ?? '-';
  return (
    <div className="settings-grid">
      <Panel title="服务">
        <KeyValues
          items={[
            ['API base', API_BASE],
            ['host', String(health?.host || settingValues.host || '-')],
            ['port', String(health?.port || settingValues.port || '-')],
          ]}
        />
      </Panel>
      <Panel title="数据库">
        <KeyValues
          items={[
            ['database path', String(settingValues.database_path || databaseValues.database_path || '-')],
            ['task context root', String(settingValues.task_context_root || '-')],
            ['WAL', String(walStatus)],
            ['busy timeout', String(busyTimeout)],
            ['foreign keys', String(foreignKeys)],
          ]}
        />
      </Panel>
      <Panel title="边界">
        <div className="boundary-list">
          <span><CheckCircle2 size={15} /> 仅本机 127.0.0.1 / localhost</span>
          <span><CheckCircle2 size={15} /> 本机 API 直接读写 codexmgr SQLite metadata</span>
          <span><CheckCircle2 size={15} /> adaptive concurrency 只展示 planner metadata，不提供 spawn / kill 控制</span>
          <span><CheckCircle2 size={15} /> 不展示 raw logs / transcript / screenshot payload / transcript overlay</span>
          <span><CheckCircle2 size={15} /> 不提供 shell / git / tmux / browser / write / test / commit / push 执行入口</span>
        </div>
      </Panel>
    </div>
  );
}
