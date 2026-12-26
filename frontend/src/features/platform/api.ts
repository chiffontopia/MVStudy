import { clearToken, getToken } from "./token";

export type ClassRelation = { class_id: string; relation: string };

export type Actor = {
  user_id: string;
  display_name: string;
  role_id: string;
  permissions: string[];
  classes: ClassRelation[];
};

export type Member = {
  user_id: string;
  display_name: string;
  relation: string;
};

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let response: Response;
  try {
    response = await fetch(`/api${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "network_error", "无法连接服务，请确认后端已启动。");
  }

  const payload = (await response.json().catch(() => null)) as
    | { error?: { code?: string; message?: string } }
    | null;

  if (!response.ok) {
    if (response.status === 401) clearToken();
    const error = payload?.error ?? {};
    throw new ApiError(
      response.status,
      error.code ?? "unexpected_error",
      error.message ?? "服务暂时不可用，请稍后再试。",
    );
  }
  return payload as T;
}

export function login(login: string, password: string): Promise<{ access_token: string }> {
  return request<{ access_token: string }>("/login", {
    method: "POST",
    body: JSON.stringify({ login, password }),
  });
}

export function fetchMe(): Promise<Actor> {
  return request<Actor>("/me");
}

export function fetchMembers(
  classId: string,
  relation?: string,
): Promise<{ items: Member[] }> {
  const query = relation ? `?relation=${encodeURIComponent(relation)}` : "";
  return request<{ items: Member[] }>(`/classes/${encodeURIComponent(classId)}/members${query}`);
}

/** U3：管理端账号条目。服务端不回传 password_hash。 */
export type AdminUser = {
  user_id: string;
  login: string;
  display_name: string;
  role_id: string;
  enabled: boolean;
};

/** U4：角色与权限码。 */
export type AdminRole = {
  role_id: string;
  name: string;
  permissions: string[];
};

export type NewUser = {
  login: string;
  display_name: string;
  password: string;
  role_id: string;
};

export type UserPatch = Partial<Pick<AdminUser, "display_name" | "role_id" | "enabled">>;
export type RolePatch = Partial<Pick<AdminRole, "name" | "permissions">>;

export function listUsers(): Promise<{ items: AdminUser[] }> {
  return request<{ items: AdminUser[] }>("/admin/users");
}

export function createUser(body: NewUser): Promise<AdminUser> {
  return request<AdminUser>("/admin/users", { method: "POST", body: JSON.stringify(body) });
}

export function updateUser(userId: string, body: UserPatch): Promise<AdminUser> {
  return request<AdminUser>(`/admin/users/${encodeURIComponent(userId)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function listRoles(): Promise<{ items: AdminRole[] }> {
  return request<{ items: AdminRole[] }>("/admin/roles");
}

export function createRole(body: AdminRole): Promise<AdminRole> {
  return request<AdminRole>("/admin/roles", { method: "POST", body: JSON.stringify(body) });
}

export function updateRole(roleId: string, body: RolePatch): Promise<AdminRole> {
  return request<AdminRole>(`/admin/roles/${encodeURIComponent(roleId)}`, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

/** P1：三种角色首页指标（字段与 docs/interfaces.md 一致）。 */
export type StudentHomeMetrics = {
  role_id: "student";
  case_count: number;
  assignment_count: number;
  to_submit: number;
};

export type TeacherHomeMetrics = {
  role_id: "teacher";
  case_count: number;
  pending_grades: number;
  active_students: number;
};

export type AdminHomeMetrics = {
  role_id: "admin";
  user_count: number;
  case_count: number;
  running_runs: number;
  open_assignments: number;
};

export type HomeMetrics = StudentHomeMetrics | TeacherHomeMetrics | AdminHomeMetrics;

export function fetchHome(): Promise<HomeMetrics> {
  return request<HomeMetrics>("/home");
}

/** 教师端展示“我发布的任务”列表（只读）。 */
export type AssignmentSummary = {
  assignment_id: string;
  class_id: string;
  case_id: string;
  version: number;
  kind: string;
  title: string;
  instructions: string;
  due_at: string;
};

export function listAssignments(): Promise<{ items: AssignmentSummary[] }> {
  return request<{ items: AssignmentSummary[] }>("/assignments");
}

/** H1：管理员健康检查（6 号提供）。 */
export type HealthService = { name: string; status: string };
export type HealthReport = { status: "ok" | "degraded"; services: HealthService[] };

export function fetchHealth(): Promise<HealthReport> {
  return request<HealthReport>("/admin/health");
}

/** 前端展示用的健康状态：把 200/503/403/网络失败分开，任何异常都不等于“正常”。 */
export type HealthView =
  | { kind: "loading" }
  | { kind: "ok"; services: HealthService[] }
  | { kind: "degraded"; services: HealthService[] }
  | { kind: "down" }
  | { kind: "forbidden" }
  | { kind: "unknown"; reason: string };

export async function loadHealth(): Promise<HealthView> {
  try {
    const report = await fetchHealth();
    if (report.status === "ok") {
      return { kind: "ok", services: report.services };
    }
    return { kind: "degraded", services: report.services };
  } catch (error) {
    if (error instanceof ApiError) {
      if (error.status === 503) return { kind: "down" };
      if (error.status === 403) return { kind: "forbidden" };
      if (error.status === 401) return { kind: "unknown", reason: "登录状态已失效，请重新登录。" };
      return { kind: "unknown", reason: error.message };
    }
    return { kind: "unknown", reason: "网络异常，无法读取健康状态。" };
  }
}
