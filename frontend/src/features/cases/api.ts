import { ApiError, request } from "../platform";

/** 页面只从本域的 api 入口取错误类型，不必知道它其实来自 platform。 */
export { ApiError };

/** C1 列表项：只含封面字段，详情才带 description 与 materials。 */
export type CaseListItem = {
  case_id: string;
  version: number;
  title: string;
  category: string;
  level: string;
};

/** C1 材料引用。visibility 用来标注"仅教师可见"。 */
export type CaseMaterial = {
  material_id: string;
  kind: string;
  file_id: string;
  title: string;
  visibility: string;
};

export type CaseDetail = CaseListItem & {
  current_version: number;
  can_publish: boolean;
  description: string;
  materials: CaseMaterial[];
  /** 14 号票：该版本绑定的登记算法。阅读版为空数组，详情页因此不显示启动入口。 */
  algorithms: { algorithm_id: string; algorithm_version: string }[];
};

/** 讲义的一节；locator 就是标题文字，5 号 RAG 与前端定位共用它。 */
export type MaterialSection = { locator: string; level: number; text: string };

/** notebook 的一个单元格；index 是它在原文件里的序号，从 1 开始。 */
export type MaterialCell = {
  index: number;
  kind: "markdown" | "code";
  source: string;
  has_output: boolean;
};

/**
 * 单份材料的解析结果，与后端 `content.py` 的返回逐字段对应。
 * `available: false` 时只有 reason，没有 format 与正文。
 */
export type MaterialContent = {
  material_id: string;
  kind: string;
  title: string;
  available: boolean;
  /** "未提供" / "文件缺失" / "无法解析：…" —— 直接可以显示给人看。 */
  reason?: string;
  media_type?: string;
  png_base64?: string;
  format?: "markdown" | "notebook" | "text" | "binary";
  sections?: MaterialSection[];
  cells?: MaterialCell[];
  language?: string;
  cell_count?: number;
  truncated?: boolean;
  text?: string;
};

export type CaseQuery = { q?: string; category?: string; level?: string };

/** C2 发布请求：材料只登记 file_id，字节由 F1 上传接口负责。 */
export type PublishMaterial = {
  file_id: string;
  kind: string;
  title: string;
  visibility: string;
};

export type PublishPayload = {
  title: string;
  category: string;
  level: string;
  description: string;
  materials: PublishMaterial[];
  algorithms?: CaseDetail["algorithms"];
};

export type PublishResult = { case_id: string; version: number };

export function listCases(params: CaseQuery = {}): Promise<{ items: CaseListItem[] }> {
  const query = new URLSearchParams();
  // 只带非空值：后端把空串也当"未筛选"，少一个参数就少一次误解。
  if (params.q) query.set("q", params.q);
  if (params.category) query.set("category", params.category);
  if (params.level) query.set("level", params.level);
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return request<{ items: CaseListItem[] }>(`/cases${suffix}`);
}

/** 按 URL 里的版本取详情——不跟随 current_version，旧链接永远旧版本。 */
export function readCase(caseId: string, version: number): Promise<CaseDetail> {
  return request<CaseDetail>(
    `/cases/${encodeURIComponent(caseId)}/versions/${version}`,
  );
}

export function readMaterial(
  caseId: string,
  version: number,
  materialId: string,
): Promise<MaterialContent> {
  return request<MaterialContent>(
    `/cases/${encodeURIComponent(caseId)}/versions/${version}/materials/${encodeURIComponent(materialId)}`,
  );
}

/** C2：在已有案例下发布下一个版本，版本号由服务端计算。 */
export function publishVersion(
  caseId: string, body: PublishPayload & { base_version?: number },
): Promise<PublishResult> {
  return request<PublishResult>(`/cases/${encodeURIComponent(caseId)}/versions`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function uploadMaterial(file: File, signal: AbortSignal): Promise<{ file_id: string }> {
  const body = new FormData();
  body.append("file", file);
  return request("/files", { method: "POST", body, signal });
}

/** C2：新建案例并发布 v1；case_id 必须是小写字母/数字/连字符的 slug。 */
export function createCase(
  body: PublishPayload & { case_id: string },
): Promise<PublishResult> {
  return request<PublishResult>("/cases", {
    method: "POST",
    body: JSON.stringify(body),
  });
}
