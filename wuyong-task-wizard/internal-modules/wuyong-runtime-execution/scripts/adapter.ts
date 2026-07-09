export type RuntimeExecutionAction =
  | "start_process"
  | "stop_process"
  | "execute_command"
  | "trigger_workflow"
  | "call_api"
  | "observe_ui"
  | "observe_backend"
  | "collect_logs";

export interface RuntimeExecutionWorkUnit {
  id?: string;
  work_unit_id?: string;
  action: RuntimeExecutionAction;
  target: string;
  params: Record<string, unknown>;
}

export interface RuntimeExecutionResult {
  work_unit_id: string;
  action: RuntimeExecutionAction;
  success: boolean;
  status: "executed" | "failed" | "blocked";
  execution_claim: "executed" | "not_executed";
  state_change: string;
  observation: {
    backend_state: Record<string, unknown>;
    frontend_state: Record<string, unknown>;
    electron_state: Record<string, unknown>;
    logs: Record<string, unknown>;
    api_response: Record<string, unknown>;
    process_state: Record<string, unknown>;
  };
  evidence: {
    artifacts: string[];
    state_delta: Array<Record<string, unknown>>;
    raw_payload_in_context: false;
  };
}

export interface RuntimeExecutionAdapter {
  execute(workUnit: RuntimeExecutionWorkUnit): Promise<RuntimeExecutionResult>;
}
