import type { Actor } from "../platform";

const tools = [
  { key: "ask", label: "课程问答", icon: "M4 4h16v12H9l-5 4z M8 9h8 M8 12h4" },
  { key: "run", label: "算法运行", icon: "M6 4v16l13-8z" },
  { key: "review", label: "代码评审", icon: "M7 7l-5 5 5 5 M17 7l5 5-5 5 M14 4l-4 16" },
  { key: "stats", label: "班级学情", icon: "M4 4v16h16 M9 15v-4 M14 15V5 M19 15V8" },
] as const;

export type AssistantTool = typeof tools[number]["key"];
export function canReadAssistantAnalytics(actor?: Actor | null) {
  return !!actor?.permissions.includes("analytics.read") && ["teacher", "admin"].includes(actor.role_id);
}

export function visibleAssistantTools(actor?: Actor | null) {
  return tools.filter(tool => tool.key !== "stats" || canReadAssistantAnalytics(actor));
}
