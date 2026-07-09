import { useState } from 'react';
import type { LucideIcon } from 'lucide-react';
import {
  Activity,
  AlertTriangle,
  FileText,
  ListChecks,
  Loader2,
  RefreshCw,
  Server,
  Settings as SettingsIcon,
  ShieldCheck,
} from 'lucide-react';
import type { ProcessItem, TabKey } from './api/types';
import {
  Overview,
  ProcessConsole,
  QueueBoard,
  ResultsCenter,
  SettingsPanel,
  TaskQueueModal,
} from './components';
import { relatedTasksForProcess } from './components/domain';
import { useCodexMgrData } from './hooks/useCodexMgrData';
import { cn } from './lib/utils';

function App() {
  const [tab, setTab] = useState<TabKey>('overview');
  const [selectedProcess, setSelectedProcess] = useState<ProcessItem | null>(null);
  const {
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
  } = useCodexMgrData();

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-block">
          <div className="brand-mark">CM</div>
          <div>
            <h1>Codex Manager</h1>
            <p>本机运行态控制台</p>
          </div>
        </div>
        <nav className="nav-stack">
          <NavButton active={tab === 'overview'} icon={Activity} label="总览" onClick={() => setTab('overview')} />
          <NavButton active={tab === 'processes'} icon={Server} label="进程控制台" onClick={() => setTab('processes')} />
          <NavButton active={tab === 'queue'} icon={ListChecks} label="任务队列看板" onClick={() => setTab('queue')} />
          <NavButton active={tab === 'results'} icon={FileText} label="结果中心" onClick={() => setTab('results')} />
          <NavButton active={tab === 'settings'} icon={SettingsIcon} label="设置" onClick={() => setTab('settings')} />
        </nav>
        <div className="safety-panel">
          <ShieldCheck size={18} />
          <p>队列任务不是执行授权；Codex 执行前仍需通过 Resume / Habit / Policy / Verification gates。</p>
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>
            <p className="eyebrow">local-only / sqlite-backed</p>
            <h2>{tabTitle(tab)}</h2>
          </div>
          <div className="toolbar-actions">
            <button className="primary-button" onClick={() => void loadAll()} disabled={busy}>
              {busy ? <Loader2 className="spin" size={16} /> : <RefreshCw size={16} />}
              刷新
            </button>
          </div>
        </header>

        {error && (
          <div className="alert-bar">
            <AlertTriangle size={18} />
            <span>{error}</span>
          </div>
        )}

        <section className="content-card">
          {tab === 'overview' && (
            <Overview metrics={metrics} events={events} processes={processes} tasks={tasks} results={results} habitRuns={habitRuns} lastLoadedAt={lastLoadedAt} />
          )}
          {tab === 'processes' && (
            <ProcessConsole processes={processes} tasks={tasks} results={results} onOpenQueue={setSelectedProcess} />
          )}
          {tab === 'queue' && (
            <QueueBoard processes={processes} tasks={tasks} results={results} onOpenQueue={setSelectedProcess} />
          )}
          {tab === 'results' && <ResultsCenter results={results} tasks={tasks} processes={processes} />}
          {tab === 'settings' && <SettingsPanel health={health} settings={settings} />}
        </section>
      </main>

      {selectedProcess && (
        <TaskQueueModal
          process={selectedProcess}
          processes={processes}
          tasks={relatedTasksForProcess(selectedProcess, tasks)}
          results={results}
          onClose={() => setSelectedProcess(null)}
          onReload={() => void loadAll()}
        />
      )}
    </div>
  );
}

function NavButton({ active, icon: Icon, label, onClick }: { active: boolean; icon: LucideIcon; label: string; onClick: () => void }) {
  return (
    <button className={cn('nav-button', active && 'active')} onClick={onClick}>
      <Icon size={18} />
      {label}
    </button>
  );
}

function tabTitle(tab: TabKey): string {
  return {
    overview: '运行态总览',
    processes: '进程控制台',
    queue: '任务队列看板',
    results: '结果中心',
    settings: '本地设置',
  }[tab];
}

export default App;
