import { onScopeDispose, ref } from "vue";
import { fetchOutput, getRun, type Run } from "./api";

export const runStatusText = { queued: "排队中", running: "运行中", succeeded: "已完成", failed: "失败" };

export function useRunResult({ interval, firstOutput, errorText }: {
  interval: number; firstOutput?: boolean; errorText: string;
}) {
  const run = ref<Run>();
  const reading = ref(false);
  const error = ref("");
  const previews = ref<Record<string, string>>({});
  let controller: AbortController | undefined;
  let timer: number | undefined;
  let currentId: string | undefined;

  function clear() {
    controller?.abort();
    window.clearTimeout(timer);
    Object.values(previews.value).forEach(url => URL.revokeObjectURL(url));
    previews.value = {};
    currentId = undefined;
    run.value = undefined;
    error.value = "";
    reading.value = false;
  }
  onScopeDispose(clear);

  function load(id: string, initial?: Run) {
    clear();
    currentId = id;
    controller = new AbortController();
    const { signal } = controller;
    const timeout = () => AbortSignal.any([signal, AbortSignal.timeout(10_000)]);
    run.value = initial;
    reading.value = true;

    async function poll() {
      try {
        const latest = await getRun(id, timeout());
        if (signal.aborted) return;
        run.value = latest;
        if (latest.status === "queued" || latest.status === "running") {
          timer = window.setTimeout(poll, interval);
          return;
        }
        if (latest.status === "succeeded") {
          for (const { file_id } of firstOutput ? latest.outputs.slice(0, 1) : latest.outputs) {
            const png = await fetchOutput(id, file_id, timeout());
            if (signal.aborted) return;
            previews.value[file_id] = URL.createObjectURL(png);
          }
        }
      } catch (failure) {
        if (!signal.aborted) error.value = failure instanceof Error ? failure.message : errorText;
      }
      if (!signal.aborted) reading.value = false;
    }
    void poll();
  }

  function retry() {
    if (currentId) load(currentId, run.value);
  }

  return { run, reading, error, previews, load, clear, retry };
}
