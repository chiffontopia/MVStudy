import { request } from "../platform";
import type { Submission } from "../submissions/api";

export type AssignmentSettings = {
  title: string;
  instructions: string;
  due_at: string;
  allow_late: boolean;
  allow_resubmit_after_grade: boolean;
};

export type NewAssignment = AssignmentSettings & {
  class_id: string;
  case_id: string;
  version: number;
  kind: "experiment" | "homework";
  reference_file_id?: string;
};

export type Assignment = Omit<NewAssignment, "reference_file_id"> & {
  assignment_id: string;
  can_edit: boolean;
  reference_file_id?: string | null;
};

export type GradeRow = {
  student_id: string;
  submission_id: string | null;
  revision: number | null;
  status: "missing" | "pending" | "graded";
  score: number | null;
  comment: string | null;
};

const assignments = "/assignments";
const assignment = (id: string) => assignments + "/" + encodeURIComponent(id);
const submission = (id: string) => "/submissions/" + encodeURIComponent(id);

export const listTasks = (signal: AbortSignal) =>
  request<{ items: Assignment[] }>(assignments + "?scope=teaching", { signal });
export const readTask = (id: string, signal: AbortSignal) =>
  request<Assignment>(assignment(id), { signal });
export const readGradebook = (id: string, signal: AbortSignal) =>
  request<{ items: GradeRow[] }>(assignment(id) + "/gradebook", { signal });
export const readSubmission = (id: string, signal: AbortSignal) =>
  request<Submission>(submission(id), { signal });
export const publishTask = (body: NewAssignment, signal: AbortSignal) =>
  request<{ assignment_id: string; recipient_count: number }>(assignments, {
    method: "POST", body: JSON.stringify(body), signal,
  });
export const updateTask = (id: string, body: Partial<AssignmentSettings>, signal: AbortSignal) =>
  request<Assignment>(assignment(id), { method: "PATCH", body: JSON.stringify(body), signal });
export const saveGrade = (id: string, score: number, comment: string, signal: AbortSignal) =>
  request<{ submission_id: string; status: "graded"; score: number; comment: string }>(submission(id) + "/grade", {
    method: "PUT", body: JSON.stringify({ score, comment }), signal,
  });
