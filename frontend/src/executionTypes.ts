/** A program exiting successfully is distinct from passing a particular suite. */
export type ExecutionScope = "public_examples" | "local_tests";
export type ExecutionStatus = "SUCCESS" | "RUNTIME_ERROR" | "COMPILE_ERROR"
  | "TIME_LIMIT_EXCEEDED" | "OUTPUT_LIMIT_EXCEEDED" | "MEMORY_LIMIT_EXCEEDED" | "SYSTEM_ERROR";

export interface ExecutionRequest {
  problem_id: number;
  language: "python";
  code: string;
  workspace_id?: string;
  scope?: ExecutionScope;
  request_id: string;
}

export interface ExecutionSession {
  token: string;
  capabilities: {
    case_counts?: Record<string, number>;
    scopes?: ExecutionScope[];
    enabled: boolean;
    engine_verified: boolean;
    configuration_valid: boolean;
    languages: string[];
    problem_ids: number[];
    judging_scope: "public_examples";
    official_accepted: false;
    max_concurrent: number;
    note: string;
  };
}

export interface ExecutionCase {
  case_id: string;
  focus?: string;
  input: unknown;
  expected: unknown;
  actual: unknown;
  passed: boolean;
  status: "passed" | "failed" | "not_run";
  error_type: string | null;
}

export type ExecutionCapabilities = ExecutionSession["capabilities"];

export interface ExecutionObservation {
  scope: ExecutionScope;
  suite_version: string;
  status: ExecutionStatus;
  passed: number;
  total: number;
  executed: number;
  all_passed: boolean;
  case_id: string | null;
  focus: string | null;
  issue: string | null;
  official_accepted: false;
}

export interface ExecutionResult {
  execution_id?: string | null;
  status: ExecutionStatus;
  stdout: string;
  stderr: string;
  exit_code: number | null;
  execution_time_ms: number | null;
  language: "python";
  problem_id: number;
  request_id: string;
  error_message: string | null;
  error_code: string | null;
  cleanup_confirmed: boolean;
  limits: Record<string, unknown>;
  judge: {
    scope: ExecutionScope;
    suite_version: string;
    passed: number;
    total: number;
    executed: number;
    all_passed: boolean;
    official_accepted: false;
    cases: ExecutionCase[];
  };
}

export interface ExecutionViewState {
  busy: boolean;
  scope?: ExecutionScope;
  result: ExecutionResult | null;
  error: string;
  stale: boolean;
}
