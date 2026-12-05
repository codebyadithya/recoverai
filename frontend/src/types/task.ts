export type TaskStatus =
  | "OPEN"
  | "IN_PROGRESS"
  | "AWAITING_APPROVAL"
  | "COMPLETED"
  | "CANCELLED";

export type TaskPriority = "LOW" | "MEDIUM" | "HIGH" | "URGENT";

export interface ResolutionTask {
  id: string;
  invoice_id: string;
  title: string;
  description?: string | null;
  task_type: string;
  priority: TaskPriority;
  status: TaskStatus;
  assigned_to?: string | null;
  due_at?: string | null;
  requires_approval: boolean;
  created_at: string;
  updated_at: string;
}

/** Assumed create payload; reconcile with docs/API_CONTRACT.md. */
export interface CreateTaskPayload {
  invoice_id: string;
  title: string;
  description?: string | null;
  task_type: string;
  priority: TaskPriority;
  assigned_to?: string | null;
  due_at?: string | null;
  requires_approval?: boolean;
}
