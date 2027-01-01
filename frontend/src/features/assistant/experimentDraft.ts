import { computed, ref } from "vue";
import { readCase, type CaseMaterial } from "../cases";
import { fetchInput, listAlgorithms, type Algorithm, type Catalog, type ParamValue } from "../experiments";
import { prepareInput, type CaseSelection, type DraftProposal, type DraftSnapshot, type ExperimentInput, type RunSelection } from "./api";

export type Draft = {
  messageId: string; selection: CaseSelection; revision: number; title: string;
  catalog: Catalog; algorithm?: Algorithm; params: Record<string, ParamValue>;
  samples: CaseMaterial[]; image?: ExperimentInput; preview?: string; loading: boolean; error: string;
  imageLoading: boolean; imageError: string;
  lastField?: string;
  suggestion?: { params: Record<string, ParamValue>; baseRevision: number };
};

export const algorithmKey = (item: Algorithm) => `${item.algorithm_id}:${item.algorithm_version}`;
export function rulesOf(draft: Draft) {
  const fields = draft.algorithm?.input_schema.properties.params.properties ?? {};
  const { low, high, ...others } = fields;
  return low && high ? { low, high, ...others } : fields;
}
export const paramLabel = (draft: Draft, name: string) => rulesOf(draft)[name]?.description ?? name;
export const paramDisplay = (value: ParamValue | undefined) => value === undefined || value === "" ? "—"
  : typeof value === "boolean" ? (value ? "是" : "否") : String(value);

export function invalidParameter(draft: Draft): { field: string; text: string } | undefined {
  const rules = rulesOf(draft);
  for (const [name, rule] of Object.entries(rules)) {
    const value = draft.params[name];
    const label = paramLabel(draft, name);
    if (rule.type === "integer" || rule.type === "number") {
      if (typeof value !== "number" || !Number.isFinite(value) || rule.type === "integer" && !Number.isInteger(value)) {
        return { field: name, text: `请填写${label}${rule.type === "integer" ? "（整数）" : ""}。` };
      }
      if (value < (rule.minimum ?? -Infinity) || value > (rule.maximum ?? Infinity)) {
        return { field: name, text: `${label}超出范围（${rule.minimum}–${rule.maximum}）。` };
      }
    } else if (rule.type === "string" && (typeof value !== "string" || !value.trim()
      || (rule.enum ? !rule.enum.includes(value) : value.length < (rule.minLength ?? 1) || value.length > (rule.maxLength ?? Infinity)))) {
      return { field: name, text: `请检查${label}。` };
    }
  }
  if ("low" in rules && "high" in rules && Number(draft.params.low) >= Number(draft.params.high)) {
    return { field: "high", text: "高阈值必须大于低阈值。" };
  }
  if ("hue_min" in rules && Number(draft.params.hue_min) > Number(draft.params.hue_max)) {
    return { field: "hue_min", text: "色相下限不能大于上限。" };
  }
  for (const field of ["filter_size", "kernel_size"]) {
    if (field in rules && Number(draft.params[field]) % 2 === 0) return { field, text: "核尺寸必须是奇数。" };
  }
}

/** 42 的输入：只从当前卡片构造，不从消息正文或旧回执取值。 */
export function confirmationCandidate(draft: Draft, conversation_id: string, canRun: boolean): RunSelection | undefined {
  if (!canRun || !draft.algorithm || !draft.image || draft.loading || draft.imageLoading || invalidParameter(draft)) return;
  return { conversation_id, message_id: draft.messageId, ...draft.selection,
    algorithm_id: draft.algorithm.algorithm_id, algorithm_version: draft.algorithm.algorithm_version,
    input_file_id: draft.image.file_id, params: { ...draft.params } };
}

const messageOf = (error: unknown) => error instanceof Error ? error.message : "服务暂不可用。";

export function useExperimentDraft() {
  const drafts = ref<Record<string, Draft>>({});
  const activeKey = ref("");
  const panelKey = ref("");
  const panel = computed(() => drafts.value[panelKey.value]);
  const active = computed(() => drafts.value[activeKey.value]);
  const imageRequests = new Map<string, AbortController>();

  function reset() {
    for (const controller of imageRequests.values()) controller.abort();
    imageRequests.clear();
    for (const preview of new Set(Object.values(drafts.value).map(item => item.preview))) if (preview) URL.revokeObjectURL(preview);
    drafts.value = {};
    activeKey.value = panelKey.value = "";
  }

  function open(messageId: string) {
    activeKey.value = panelKey.value = messageId;
  }

  function clearContext() {
    activeKey.value = panelKey.value = "";
  }

  function choose(item: Draft, key: string) {
    const algorithm = item.catalog.items.find(candidate => algorithmKey(candidate) === key);
    if (algorithm === item.algorithm) return;
    item.algorithm = algorithm;
    item.params = Object.fromEntries(Object.entries(rulesOf(item)).map(([name, rule]) => [name, rule.default ?? (rule.type === "boolean" ? false : "")]));
    item.revision++;
    item.lastField = undefined;
    item.suggestion = undefined;
  }

  async function load(item: Draft) {
    item.loading = true;
    item.error = "";
    try {
      const [detail, catalog] = await Promise.all([
        readCase(item.selection.case_id, item.selection.version), listAlgorithms(item.selection.case_id, item.selection.version),
      ]);
      item.title = detail.title;
      item.samples = detail.materials.filter(candidate => candidate.kind === "dataset");
      item.catalog = catalog;
      if (catalog.items.length === 1) choose(item, algorithmKey(catalog.items[0]));
    } catch (error) {
      item.error = messageOf(error);
    } finally {
      item.loading = false;
    }
  }

  async function setImage(item: Draft, source: File | string) {
    imageRequests.get(item.messageId)?.abort();
    const controller = new AbortController();
    imageRequests.set(item.messageId, controller);
    const { signal } = controller;
    item.revision++;
    item.suggestion = undefined;
    item.imageLoading = true;
    item.imageError = "";
    try {
      const input = await prepareInput(typeof source === "string" ? { ...item.selection, material_id: source } : source, signal);
      if (signal.aborted) return;
      const file = typeof source === "string" ? await fetchInput(input.file_id) : source.slice(0, source.size, input.media_type);
      if (signal.aborted) return;
      if (item.preview && !Object.values(drafts.value).some(other => other !== item && other.preview === item.preview)) {
        URL.revokeObjectURL(item.preview);
      }
      item.image = input;
      item.preview = URL.createObjectURL(file);
    } catch (error) {
      if (!signal.aborted) item.imageError = messageOf(error);
    } finally {
      if (!signal.aborted) {
        item.imageLoading = false;
        imageRequests.delete(item.messageId);
      }
    }
  }

  function change(item: Draft, params: Record<string, ParamValue>) {
    item.params = { ...item.params, ...params };
    item.revision++;
    item.suggestion = undefined;
    item.lastField = Object.keys(params).length === 1 ? Object.keys(params)[0] : undefined;
  }

  function snapshot(item: Draft): DraftSnapshot {
    const suggested = Object.keys(item.suggestion?.params ?? {});
    const focus = suggested.length === 1 ? suggested[0] : item.lastField;
    return { ...item.selection, revision: item.revision,
      algorithm_id: item.algorithm?.algorithm_id ?? null, algorithm_version: item.algorithm?.algorithm_version ?? null,
      ...(focus ? { focus } : {}),
      params: Object.fromEntries(Object.entries(item.params).filter(([name, value]) =>
        typeof value !== "string" || rulesOf(item)[name]?.enum?.includes(value))),
    };
  }

  function receive(proposal: DraftProposal, messageId: string, origin: Draft | undefined, title?: string) {
    if ("case" in proposal) {
      if (!drafts.value[messageId]) {
        drafts.value[messageId] = { messageId, selection: proposal.case, revision: 1, title: title ?? "实验草稿",
          catalog: { items: [] }, params: {}, samples: [], loading: true, error: "", imageLoading: false, imageError: "" };
        void load(drafts.value[messageId]);
      }
      open(messageId);
    } else if (origin && origin === active.value && origin.revision === proposal.base_revision
      && Object.keys(proposal.params).every(key => Object.prototype.hasOwnProperty.call(rulesOf(origin), key))) {
      if (proposal.apply && !invalidParameter({ ...origin, params: { ...origin.params, ...proposal.params } })) change(origin, proposal.params);
      else origin.suggestion = { params: proposal.params, baseRevision: proposal.base_revision };
    }
  }

  function fork(messageId: string, source: Draft) {
    drafts.value[messageId] = { ...source, messageId, params: { ...source.params }, suggestion: undefined };
    open(messageId);
    return drafts.value[messageId];
  }

  return { drafts, panelKey, panel, active, reset, open, clearContext, choose, load, setImage, change, snapshot, receive, fork };
}
