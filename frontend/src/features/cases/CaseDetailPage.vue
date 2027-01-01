<script setup lang="ts">
/**
 * C1 详情页：讲义章节 / notebook 单元格 / 习题纯文本 / 教师答案。
 *
 * 三条铁律，写错任何一条都是安全事故或线上故障：
 *
 * 1. **绝不用 `v-html`。** 材料是用户上传的内容，任何一份讲义里写个
 *    `<script>` 或 `<img onerror>` 都能偷走 token。全部走 `{{ }}` 与 `<pre>`，
 *    Vue 会转义，尖括号只会显示成文字。
 * 2. **不自己判断"能不能看"。** 学生看不到 answer，是因为后端 `visible_materials`
 *    没把它放进响应，不是因为这页藏了个 iframe 或者 CSS 隐藏。
 * 3. **一份材料坏了不能拖垮整页。** 每份材料单独请求、单独降级，
 *    用 `Promise.allSettled` 那种思路：谁的字节没了就只在那一块显示原因。
 */

import { computed, onUnmounted, reactive, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import {
  ApiError,
  readCase,
  readMaterial,
  type CaseDetail,
  type CaseMaterial,
  type MaterialContent,
  type PublishResult,
} from "./api";
import CaseEditor from "./CaseEditor.vue";
import { caseFilters, caseSourceAnchor } from "./navigation";

const KIND_LABELS: Record<string, string> = {
  lecture: "讲义",
  code: "代码",
  dataset: "数据",
  exercise: "习题",
  answer: "答案",
  reference: "参考实现",
  image: "图像",
  annotation: "标注",
  curve: "曲线",
};

const route = useRoute();
const router = useRouter();

const caseId = computed(() => String(route.params.caseId ?? ""));
/** URL 上的版本是字符串，`/versions/abc` 不该发一次注定 404 的请求。 */
const version = computed(() => {
  const parsed = Number(route.params.version);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : 0;
});

const detail = ref<CaseDetail | null>(null);
const contents = reactive<Record<string, MaterialContent | undefined>>({});
const failures = reactive<Record<string, string>>({});
const loadingIds = ref<string[]>([]);
const editing = ref(false);
const publishedVersion = ref<PublishResult | null>(null);

const loading = ref(true);
const error = ref("");
const expired = ref(false);
/** 404 单独一种状态：链接贴错了还是案例被删了，说清楚比一句"加载失败"有用。 */
const missing = ref(false);

/**
 * 14 号票：只有绑定了算法的版本才有实验入口。
 * 阅读版（algorithms 为空）不显示按钮——不是隐藏，而是这个版本确实没有可运行的东西。
 */
const experimentPath = computed(() => ({
  name: "case-experiments",
  params: { caseId: caseId.value, version: version.value },
  query: {
    ...caseFilters(route.query),
    sample: detail.value?.materials.find((m) => m.kind === "dataset")?.material_id,
  },
}));
const listPath = computed(() => ({ name: "cases", query: caseFilters(route.query) }));
const assistantPath = computed(() => ({
  name: "assistant",
  query: { chat: "new", case_id: caseId.value, version: version.value },
}));
const versionPath = (targetVersion: number) => ({
  name: "case-detail",
  params: { caseId: caseId.value, version: targetVersion },
  query: caseFilters(route.query),
});
const algorithmLabels = computed(() =>
  (detail.value?.algorithms ?? [])
    .map((item) => `${item.algorithm_id} v${item.algorithm_version}`)
    .join("、"),
);

function messageOf(cause: unknown): string {
  return cause instanceof ApiError ? cause.message : "加载失败，请稍后重试。";
}

function contentOf(materialId: string): MaterialContent | undefined {
  return contents[materialId];
}

function failureOf(materialId: string): string {
  return failures[materialId] ?? "";
}

function isLoading(materialId: string): boolean {
  return loadingIds.value.includes(materialId);
}

function kindLabel(kind: string): string {
  return KIND_LABELS[kind] ?? kind;
}

let context = 0;
onUnmounted(() => { context++; });

async function loadContents(materials: CaseMaterial[], id: string, ver: number, active: number): Promise<void> {
  loadingIds.value = materials.map((item) => item.material_id);
  await Promise.all(
    materials.map(async (item) => {
      try {
        const data = await readMaterial(id, ver, item.material_id);
        if (active === context) contents[item.material_id] = data;
      } catch (cause) {
        // 单份材料失败只影响它自己；403/404 都不该让整页变成错误页。
        if (active === context) failures[item.material_id] = messageOf(cause);
      } finally {
        if (active === context) loadingIds.value = loadingIds.value.filter((id) => id !== item.material_id);
      }
    }),
  );
}

async function load(): Promise<void> {
  const active = ++context;
  const id = caseId.value;
  const ver = version.value;
  Object.keys(contents).forEach((key) => delete contents[key]);
  Object.keys(failures).forEach((key) => delete failures[key]);
  loadingIds.value = [];
  loading.value = true;
  error.value = "";
  expired.value = false;
  missing.value = false;
  detail.value = null;

  if (!version.value) {
    missing.value = true;
    loading.value = false;
    return;
  }

  try {
    const data = await readCase(id, ver);
    if (active !== context) return;
    detail.value = data;
  } catch (cause) {
    if (active !== context) return;
    if (cause instanceof ApiError && cause.status === 404) missing.value = true;
    expired.value = cause instanceof ApiError && cause.status === 401;
    error.value = messageOf(cause);
    loading.value = false;
    return;
  }
  loading.value = false;
  void loadContents(detail.value.materials, id, ver, active);
}

async function published(result: PublishResult) {
  publishedVersion.value = result;
  editing.value = false;
  await router.push(versionPath(result.version));
}

function refresh() {
  editing.value = false;
  void load();
}

watch([caseId, version], refresh, { immediate: true });

const targetAnchor = computed(() => {
  const id = route.hash.slice(1);
  for (const item of detail.value?.materials ?? []) {
    const content = contents[item.material_id];
    if (!content?.available) continue;
    if (id === caseSourceAnchor(item.material_id, 0)
        || content.sections?.some((_, index) => id === caseSourceAnchor(item.material_id, index + 1))) return id;
  }
  return "";
});
watch(targetAnchor, id => {
  if (!id) return;
  const target = document.getElementById(id);
  target?.scrollIntoView({ block: "start" });
  target?.focus({ preventScroll: true });
}, { flush: "post" });
</script>

<template>
  <main class="mv-page">
    <p v-if="loading" class="state">加载中…</p>

    <template v-else-if="missing">
      <section class="mv-card card">
        <h1>找不到这个案例版本</h1>
        <p class="state">
          案例 <code>{{ caseId }}</code> 的第 {{ route.params.version }} 版不存在，或者从来没有发布过。
        </p>
        <RouterLink class="mv-btn" :to="listPath">返回列表</RouterLink>
      </section>
    </template>

    <template v-else-if="error">
      <section class="mv-card card">
        <h1>打不开这个案例</h1>
        <p class="state">{{ error }}</p>
        <RouterLink v-if="expired" class="mv-btn" to="/login">重新登录</RouterLink>
        <RouterLink v-else class="mv-btn" :to="listPath">返回列表</RouterLink>
      </section>
    </template>

    <CaseEditor v-else-if="detail && editing" :detail="detail"
                @cancel="editing = false" @refresh="refresh" @published="published" />

    <template v-else-if="detail">
      <header>
        <div class="head-main">
          <h1>{{ detail.title }}</h1>
          <p class="tags">
            <span class="tag">{{ detail.category }}</span>
            <span class="tag level">{{ detail.level }}</span>
            <span class="tag version">v{{ detail.version }}</span>
          </p>
          <p class="cid">{{ detail.case_id }}</p>
        </div>
        <div class="detail-actions">
          <button v-if="detail.can_publish && detail.version === detail.current_version"
                  type="button" class="mv-btn primary" @click="editing = true">编辑案例</button>
          <RouterLink v-if="detail.version !== detail.current_version" class="mv-btn"
                      :to="versionPath(detail.current_version)">查看最新版</RouterLink>
          <RouterLink class="mv-btn" :to="assistantPath">问助教</RouterLink>
          <RouterLink class="mv-btn" :to="listPath">返回列表</RouterLink>
        </div>
      </header>

      <p v-if="publishedVersion?.case_id === detail.case_id && publishedVersion.version === detail.version"
         class="publication" role="status">第 {{ detail.version }} 版已发布。</p>
      <section class="mv-card card">
        <h2>说明</h2>
        <p class="desc">{{ detail.description }}</p>
        <p class="meta">
          材料 {{ detail.materials.length }} 份<template v-if="detail.algorithms.length">
            · 算法 {{ detail.algorithms.length }} 个</template>
        </p>
        <div v-if="detail.algorithms.length" class="launch">
          <p class="bound">已绑定算法：{{ algorithmLabels }}</p>
          <RouterLink class="mv-btn primary" :to="experimentPath">启动实验</RouterLink>
        </div>
        <p v-else class="meta">本版未绑定算法，只提供阅读材料。</p>
      </section>

      <section v-if="!detail.materials.length" class="mv-card card">
        <p class="state">这个版本没有你可以看到的材料。</p>
      </section>

      <article
        v-for="material in detail.materials"
        :key="material.material_id"
        :id="caseSourceAnchor(material.material_id, 0)"
        tabindex="-1"
        class="mv-card card material"
      >
        <header class="material-head">
          <h2>{{ material.title }}</h2>
          <p class="material-tags">
            <span class="tag">{{ kindLabel(material.kind) }}</span>
            <span v-if="material.visibility === 'staff'" class="tag staff">仅教师可见</span>
            <span class="mid">{{ material.material_id }}</span>
          </p>
        </header>

        <p v-if="isLoading(material.material_id)" class="state">加载中…</p>

        <p v-else-if="failureOf(material.material_id)" class="state warn">
          无法加载：{{ failureOf(material.material_id) }}
        </p>

        <p v-else-if="!contentOf(material.material_id)" class="state">加载中…</p>

        <!-- 解析失败 / 缺件：只降级这一块，给的是人话原因。 -->
        <p
          v-else-if="!contentOf(material.material_id)?.available"
          class="state unavailable"
        >
          {{ contentOf(material.material_id)?.reason ?? "未提供" }}
        </p>

        <!-- 讲义：逐节 <pre>，节标题带锚点。 -->
        <template v-else-if="contentOf(material.material_id)?.format === 'markdown'">
          <p
            v-if="!contentOf(material.material_id)?.sections?.length"
            class="state unavailable"
          >
            这份讲义没有可展示的章节。
          </p>
          <div
            v-for="(section, index) in contentOf(material.material_id)?.sections || []"
            :key="index"
            class="section"
            :class="{ intro: section.level === 0 }"
          >
            <h3 :id="caseSourceAnchor(material.material_id, index + 1)" tabindex="-1" class="section-title">
              {{ section.locator }}
              <a
                class="anchor"
                :href="'#' + caseSourceAnchor(material.material_id, index + 1)"
                :aria-label="`本节锚点：${section.locator}`"
                >#</a
              >
            </h3>
            <!-- 标题紧跟标题时，这一节的正文是空的：只出标题，不要一个空灰框。 -->
            <pre v-if="section.text" class="body">{{ section.text }}</pre>
          </div>
        </template>

        <!-- notebook：序号 + 源码，输出一律不展示（它属于活动内容）。 -->
        <template v-else-if="contentOf(material.material_id)?.format === 'notebook'">
          <p class="meta">
            共 {{ contentOf(material.material_id)?.cell_count ?? 0 }} 个单元格 · 语言
            {{ contentOf(material.material_id)?.language ?? "python" }}
          </p>
          <ol class="cells">
            <li
              v-for="cell in contentOf(material.material_id)?.cells || []"
              :key="cell.index"
              class="cell"
              :class="cell.kind"
            >
              <div class="cell-head">
                <span class="cell-index">[{{ cell.index }}]</span>
                <span class="cell-kind">{{ cell.kind === "code" ? "代码" : "说明" }}</span>
                <span v-if="cell.has_output" class="cell-flag" title="输出属于活动内容，本页不渲染">
                  含输出（未展示）
                </span>
              </div>
              <pre class="cell-source">{{ cell.source }}</pre>
            </li>
          </ol>
        </template>

        <!-- 纯文本（习题常见）。 -->
        <template v-else-if="contentOf(material.material_id)?.format === 'text'">
          <pre class="body">{{ contentOf(material.material_id)?.text }}</pre>
          <a
            v-if="material.kind === 'code' && contentOf(material.material_id)?.media_type === 'text/x-python'"
            class="download"
            :href="'data:text/plain;charset=utf-8,' + encodeURIComponent(contentOf(material.material_id)?.text ?? '')"
            download="example.py"
          >下载 example.py</a>
        </template>

        <template v-else-if="contentOf(material.material_id)?.png_base64">
          <img
            class="sample"
            :src="'data:image/png;base64,' + contentOf(material.material_id)?.png_base64"
            :alt="detail.title + '：' + material.title"
          />
          <a class="download" :href="'data:image/png;base64,' + contentOf(material.material_id)?.png_base64" download="sample.png">
            下载 sample.png
          </a>
        </template>

        <template v-else>
          <p class="state">
            二进制材料，本页不内嵌展示。文件编号
            <code>{{ material.file_id }}</code>
          </p>
        </template>

        <p v-if="contentOf(material.material_id)?.truncated" class="meta warn">
          内容过长，只展示了前一部分。
        </p>
      </article>

    </template>
  </main>
</template>

<style scoped>
header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}
.detail-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.publication { color: #12633c; font-weight: 600; }
.head-main {
  min-width: 0;
}
.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 8px 0 0;
}
.tag {
  padding: 1px 8px;
  border-radius: 999px;
  background: #eff4ff;
  color: var(--accent);
  font-size: 12px;
}
.tag.level {
  background: #f4f3ff;
  color: #5925dc;
}
.tag.version {
  background: #f2f4f7;
  color: #475467;
  font-family: Consolas, "Courier New", monospace;
}
.tag.staff {
  background: #fffaeb;
  color: #b54708;
}
.cid {
  margin: 6px 0 0;
  color: #98a2b3;
  font-family: Consolas, "Courier New", monospace;
  font-size: 12px;
}
.card {
  margin-bottom: 14px;
}
h2 {
  margin: 0 0 10px;
  font-size: 14px;
  font-weight: 600;
  color: #344054;
}
.desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.8;
  color: #1f2933;
  white-space: pre-wrap;
}
.meta {
  margin: 10px 0 0;
  color: #667085;
  font-size: 12px;
}
.meta.warn {
  color: #b54708;
}
/* 14 号票：绑定算法的版本才出现的启动入口。 */
.launch {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed #e2e6ec;
}
.bound {
  margin: 0;
  color: #475467;
  font-size: 12px;
  font-family: Consolas, "Courier New", monospace;
}
.sample {
  display: block;
  max-width: 100%;
  border-radius: 6px;
}
.download {
  display: inline-block;
  padding: 12px 0 4px;
  color: var(--accent);
  font-size: 14px;
  text-underline-offset: 3px;
}
.material-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}
.material-head h2 {
  margin: 0;
  font-size: 15px;
  color: #1f2933;
}
.material-tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin: 0;
}
.mid {
  color: #98a2b3;
  font-family: Consolas, "Courier New", monospace;
  font-size: 11px;
}
.section {
  margin-top: 16px;
}
.section:first-of-type {
  margin-top: 0;
}
.section.intro .section-title {
  color: #98a2b3;
  font-size: 12px;
  font-weight: 500;
}
.material, .section-title { scroll-margin-top: 80px; }
.material:target, .section-title:target { outline: 2px solid var(--accent); outline-offset: 3px; }
.section-title {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin: 0 0 6px;
  font-size: 14px;
  font-weight: 600;
  color: #344054;
}
.anchor {
  color: #c3cad5;
  font-size: 12px;
  text-decoration: none;
}
.anchor:hover {
  color: var(--accent);
}
.body,
.cell-source {
  margin: 0;
  padding: 12px 14px;
  background: #f8fafc;
  border: 1px solid #eef1f5;
  border-radius: 8px;
  color: #1f2933;
  font-size: 13px;
  line-height: 1.75;
  /* 材料是纯文本：保留原始换行与缩进，长行自动折行而不是横向撑破页面。 */
  white-space: pre-wrap;
  word-break: break-word;
  overflow-x: auto;
}
.cells {
  margin: 0;
  padding: 0;
  list-style: none;
}
.cell {
  margin-bottom: 12px;
}
.cell:last-child {
  margin-bottom: 0;
}
.cell-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  font-size: 12px;
  color: #667085;
}
.cell-index {
  font-family: Consolas, "Courier New", monospace;
  color: #98a2b3;
}
.cell.markdown .cell-source {
  background: #fbfbfc;
  color: #475467;
  font-family: inherit;
}
.cell.code .cell-source {
  font-family: Consolas, "Courier New", monospace;
}
.cell-flag {
  padding: 0 6px;
  border-radius: 999px;
  background: #f2f4f7;
  color: #667085;
  font-size: 11px;
}
.state {
  margin: 0;
  color: #667085;
  font-size: 13px;
  line-height: 1.7;
}
.state.warn {
  color: #b42318;
}
.state.unavailable {
  color: #98a2b3;
}
</style>
