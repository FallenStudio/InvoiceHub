<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { copyTextToClipboard } from "../settingsHelpers";
import {
  TAX_KB_REGIONS,
  TAX_KB_TAGS,
  extractTaxKbError,
  type TaxKbAuthorityLevel,
  type TaxKbNoteItem,
  useTaxKbStore,
} from "../stores/taxKb";
import { buildTaxKbAgentPrompt } from "../taxKbMarkdown";
import { toast } from "../toast";
import WsModal from "./WsModal.vue";

const props = withDefaults(
  defineProps<{
    open: boolean;
    editingNote?: TaxKbNoteItem | null;
    noteCompanyId?: string | null;
    noteCompanyName?: string | null;
    readonlyReason?: string;
    defaultDoc?: {
      doc_id: string;
      doc_no?: string | null;
      title: string;
      authority_level: TaxKbAuthorityLevel;
      content_hash?: string;
      effective_status?: string;
      tax_tags?: readonly string[];
    } | null;
  }>(),
  { editingNote: null, noteCompanyId: null, noteCompanyName: null, readonlyReason: "", defaultDoc: null },
);

const emit = defineEmits<{
  close: [];
  saved: [note: TaxKbNoteItem];
}>();

const store = useTaxKbStore();

const inputMode = ref<"structured" | "markdown">("structured");
const noteId = ref("");
const title = ref("");
const bodyMd = ref("");
const rawMarkdown = ref("");
const agentSource = ref("workbuddy");
const reviewStatus = ref<"ai_draft" | "human_reviewed">("ai_draft");
const regionCode = ref("000000");
const selectedTags = ref<string[]>([]);
const relatedDocIdsText = ref("");
const pinRelatedDocs = ref(true);
const formError = ref("");
const formReasons = ref<string[]>([]);
const conflictRevision = ref<number | undefined>(undefined);

// Snapshot the target scope when the modal opens so switching companies mid-draft
// can never silently write Company A's sensitive notes into Company B or global notes.
const draftCompanyId = ref<string | null>(null);
const draftCompanyName = ref<string | null>(null);
const scopeDrifted = computed(
  () => props.open && draftCompanyId.value !== (props.noteCompanyId || null),
);
const isCompanyScope = computed(() => Boolean(draftCompanyId.value));
const scopeLabel = computed(() => (isCompanyScope.value ? "本公司" : "全局"));
const isEdit = computed(() => Boolean(props.editingNote));
const modalTitle = computed(() =>
  isEdit.value
    ? `编辑${scopeLabel.value}解读笔记`
    : (isCompanyScope.value
      ? `新建 / 粘贴本公司解读笔记${draftCompanyName.value ? `（${draftCompanyName.value}）` : ""}`
      : "新建 / 粘贴外部 Agent 解读笔记"),
);
const modalSubtitle = computed(() =>
  isCompanyScope.value
    ? "本公司笔记保存在当前公司资料夹「税务解读笔记」内，可写本公司名称与税号；不会进入全局笔记或公共知识库。"
    : "全局笔记独立保存于本机笔记目录，清缓存不会删除；写入前将自动拦截公司名称、税号、发票号及营业额。",
);
const submitDisabled = computed(
  () => store.noteSaving || scopeDrifted.value || Boolean(props.readonlyReason),
);

function buildFrontmatterTemplate(): string {
  const doc = props.defaultDoc;
  const tags = doc?.tax_tags?.length ? doc.tax_tags : ["增值税"];
  return [
    "---",
    "schema: invoicehub.tax_kb.note/1",
    `note_id: ${doc ? `kb-${doc.doc_id.slice(0, 8)}-note` : "tax-practice-note"}`,
    `title: ${doc ? `${doc.title}实务解读` : "请填写脱敏实务解读标题"}`,
    "author_kind: external_agent",
    "agent_source: workbuddy",
    "review_status: ai_draft",
    `tax_tags: ${JSON.stringify(tags)}`,
    'region_code: "000000"',
    ...(doc
      ? [
          "related_docs:",
          `  - doc_id: "${doc.doc_id}"`,
          `    doc_no: "${doc.doc_no || ""}"`,
          `    authority_level: ${doc.authority_level}`,
          `    title: "${doc.title}"`,
          `    source_content_hash: "${doc.content_hash || ""}"`,
        ]
      : ["related_docs: []"]),
    "---",
    "",
    "## 核心结论与适用边界",
    "",
    "- 说明要点（禁止包含真实公司名称、税号或营业额）[依据：第一条]",
  ].join("\n");
}

function resetForm(): void {
  draftCompanyId.value = props.noteCompanyId || null;
  draftCompanyName.value = props.noteCompanyName || null;
  formError.value = "";
  formReasons.value = [];
  conflictRevision.value = undefined;
  if (props.editingNote) {
    inputMode.value = "structured";
    noteId.value = props.editingNote.note_id;
    title.value = props.editingNote.title;
    bodyMd.value = props.editingNote.body_md ?? "";
    rawMarkdown.value = props.editingNote.raw_markdown ?? "";
    agentSource.value = props.editingNote.agent_source || "workbuddy";
    reviewStatus.value = props.editingNote.review_status;
    regionCode.value = props.editingNote.region_code || "000000";
    selectedTags.value = [...(props.editingNote.tax_tags ?? [])];
    relatedDocIdsText.value = props.editingNote.related_docs.map((d) => d.doc_id).join(", ");
    pinRelatedDocs.value = false;
  } else {
    inputMode.value = "structured";
    noteId.value = "";
    title.value = props.defaultDoc ? `${props.defaultDoc.title}实务解读` : "";
    bodyMd.value = "";
    rawMarkdown.value = buildFrontmatterTemplate();
    agentSource.value = "workbuddy";
    reviewStatus.value = "ai_draft";
    regionCode.value = "000000";
    selectedTags.value = props.defaultDoc?.tax_tags ? [...props.defaultDoc.tax_tags] : [];
    relatedDocIdsText.value = props.defaultDoc?.doc_id ?? "";
    pinRelatedDocs.value = true;
  }
}

watch(
  () => [props.open, props.editingNote?.note_id, props.defaultDoc?.doc_id],
  ([open]) => {
    if (open) resetForm();
  },
  { immediate: true },
);

function toggleTag(tag: string): void {
  if (selectedTags.value.includes(tag)) {
    selectedTags.value = selectedTags.value.filter((t) => t !== tag);
  } else if (selectedTags.value.length < 20) {
    selectedTags.value = [...selectedTags.value, tag];
  }
}

function fillTemplate(): void {
  rawMarkdown.value = buildFrontmatterTemplate();
  formError.value = "";
  formReasons.value = [];
}

async function copyMcpWritebackInstruction(): Promise<void> {
  const doc = props.defaultDoc;
  if (!doc) return;
  const prompt = buildTaxKbAgentPrompt({
    docId: doc.doc_id,
    title: doc.title,
    docNo: doc.doc_no,
    effectiveStatus: doc.effective_status || "VALID",
    authorityLevel: doc.authority_level,
    contentHash: doc.content_hash,
    taxTags: selectedTags.value.length ? selectedTags.value : doc.tax_tags,
    includeFullText: false,
    includeReturnTemplate: false,
    includeMcpWriteback: true,
    focusQuestion: "请先读取并完整解读本政策的核心结论、适用前提与实务要点，完成后直接调用 invoicehub.propose_tax_note 提交待审批脱敏全局笔记。",
  });
  try {
    await copyTextToClipboard(prompt);
    toast("已复制 MCP 回写笔记指令：发给已配对 Agent 后在页面点「批准并保存」即可自动生成笔记");
  } catch {
    toast("写入剪贴板失败，请手动复制", "error");
  }
}

async function onSubmit(): Promise<void> {
  if (submitDisabled.value) return;
  formError.value = "";
  formReasons.value = [];
  conflictRevision.value = undefined;
  const targetCompanyId = draftCompanyId.value;

  const relatedIds = relatedDocIdsText.value
    .split(/[\s,，]+/)
    .map((item) => item.trim())
    .filter(Boolean);

  try {
    let saved: TaxKbNoteItem;
    if (inputMode.value === "markdown") {
      if (!rawMarkdown.value.trim()) {
        formError.value = "请粘贴包含 YAML Frontmatter 的 Markdown 笔记文本。";
        return;
      }
      if (isEdit.value && props.editingNote) {
        saved = await store.updateNote(
          props.editingNote.note_id,
          {
            revision: props.editingNote.revision,
            raw_markdown: rawMarkdown.value,
            pin_related_docs: pinRelatedDocs.value,
          },
          targetCompanyId,
        );
      } else {
        saved = await store.createNote(
          {
            raw_markdown: rawMarkdown.value,
            pin_related_docs: pinRelatedDocs.value,
          },
          targetCompanyId,
        );
      }
    } else {
      if (!title.value.trim() || !bodyMd.value.trim()) {
        formError.value = "请填写笔记标题和 Markdown 正文。";
        return;
      }
      const relatedDocsPayload = relatedIds.map((doc_id) => {
        if (props.defaultDoc && props.defaultDoc.doc_id === doc_id) {
          return {
            doc_id,
            doc_no: props.defaultDoc.doc_no ?? undefined,
            authority_level: props.defaultDoc.authority_level,
            title: props.defaultDoc.title,
            source_content_hash: props.defaultDoc.content_hash,
          };
        }
        return { doc_id };
      });
      if (isEdit.value && props.editingNote) {
        saved = await store.updateNote(
          props.editingNote.note_id,
          {
            revision: props.editingNote.revision,
            title: title.value.trim(),
            body_md: bodyMd.value,
            agent_source: agentSource.value,
            review_status: reviewStatus.value,
            tax_tags: selectedTags.value,
            region_code: regionCode.value,
            related_docs: relatedDocsPayload,
            pin_related_docs: pinRelatedDocs.value,
          },
          targetCompanyId,
        );
      } else {
        saved = await store.createNote(
          {
            note_id: noteId.value.trim() || undefined,
            title: title.value.trim(),
            body_md: bodyMd.value,
            author_kind: agentSource.value === "manual" ? "user" : "external_agent",
            agent_source: agentSource.value,
            review_status: reviewStatus.value,
            tax_tags: selectedTags.value,
            region_code: regionCode.value,
            related_docs: relatedDocsPayload,
            pin_related_docs: pinRelatedDocs.value,
          },
          targetCompanyId,
        );
      }
    }
    toast(isEdit.value ? `已保存${scopeLabel.value}解读笔记` : `已归档为${scopeLabel.value}解读笔记`);
    emit("saved", saved);
    emit("close");
  } catch (cause) {
    const parsed = extractTaxKbError(cause);
    formError.value = parsed.message;
    formReasons.value = parsed.reasons;
    conflictRevision.value = parsed.revision;
  }
}
</script>

<template>
  <WsModal
    :open="open"
    :title="modalTitle"
    :subtitle="modalSubtitle"
    :closable="!store.noteSaving"
    wide
    @close="emit('close')"
  >
    <div class="tax-kb-modal-form">
      <p v-if="scopeDrifted" class="banner banner--error" role="alert">
        当前公司或笔记归档范围已切换，为防止跨公司错写已锁定保存。请关闭弹窗并在目标范围重新打开。
      </p>
      <p v-else-if="readonlyReason" class="banner banner--error" role="alert">{{ readonlyReason }}</p>
      <div v-if="!isEdit && !isCompanyScope && defaultDoc" class="tax-kb-mcp-hint" role="note">
        <span>已接入 WorkBuddy / Codex 等 MCP 客户端？无需手动粘贴，可直接让 Agent 解读后调用 <strong>propose_tax_note</strong> 发起回写提案，你在页面点击「批准并保存」即可自动生成笔记。</span>
        <button type="button" class="ghost" @click="copyMcpWritebackInstruction">复制 MCP 回写指令</button>
      </div>
      <div class="period-segment" role="group" aria-label="笔记录入模式">
        <button
          type="button"
          :aria-pressed="inputMode === 'structured'"
          @click="inputMode = 'structured'"
        >结构化表单</button>
        <button
          type="button"
          :aria-pressed="inputMode === 'markdown'"
          @click="inputMode = 'markdown'"
        >粘贴完整 .md（含 Frontmatter）</button>
      </div>

      <div v-if="formError" class="banner banner--error" role="alert">
        <strong>{{ formError }}</strong>
        <p v-if="conflictRevision !== undefined" class="muted">
          服务端当前最新修订号为 r{{ conflictRevision }}，请先关闭后刷新最新笔记再编辑。
        </p>
        <ul v-if="formReasons.length">
          <li v-for="(reason, idx) in formReasons" :key="idx">{{ reason }}</li>
        </ul>
      </div>

      <template v-if="inputMode === 'markdown'">
        <div class="actions">
          <button type="button" class="ghost" @click="fillTemplate">填充标准 Frontmatter 模板</button>
        </div>
        <label class="field">
          <span>完整 Markdown 笔记（需以 --- YAML Frontmatter 开头）</span>
          <textarea
            v-model="rawMarkdown"
            rows="14"
            class="tax-kb-textarea"
            placeholder="---&#10;schema: invoicehub.tax_kb.note/1&#10;title: ...&#10;---"
          />
        </label>
      </template>

      <template v-else>
        <div class="tax-kb-form-grid">
          <label class="field">
            <span>{{ isCompanyScope ? "笔记标题" : "笔记标题（脱敏）" }}</span>
            <input v-model="title" maxlength="200" placeholder="例如：小规模纳税人月度/季度免税实务口径">
          </label>
          <label v-if="!isEdit" class="field">
            <span>笔记编号（可选，小写字母/数字/-/_）</span>
            <input v-model="noteId" maxlength="64" placeholder="留空自动生成，如 vat-threshold-2026">
          </label>
        </div>

        <div class="tax-kb-form-grid">
          <label class="field">
            <span>产出方</span>
            <select v-model="agentSource">
              <option value="workbuddy">WorkBuddy</option>
              <option value="codex">Codex</option>
              <option value="claude_code">Claude Code</option>
              <option value="manual">人工整理</option>
              <option value="other">其他外部 Agent</option>
            </select>
          </label>
          <label class="field">
            <span>复核状态</span>
            <select v-model="reviewStatus">
              <option value="ai_draft">AI 预解读草稿（仅供参考）</option>
              <option value="human_reviewed">已人工复核（仍以原文为准）</option>
            </select>
          </label>
          <label class="field">
            <span>适用地区</span>
            <select v-model="regionCode">
              <option v-for="reg in TAX_KB_REGIONS" :key="reg.code" :value="reg.code">{{ reg.label }}</option>
            </select>
          </label>
        </div>

        <div class="field">
          <span>税种标签</span>
          <div class="tax-kb-tag-picker">
            <button
              v-for="tag in TAX_KB_TAGS"
              :key="tag"
              type="button"
              class="tag"
              :class="{ 'pill-ok': selectedTags.includes(tag) }"
              @click="toggleTag(tag)"
            >{{ tag }}</button>
          </div>
        </div>

        <details>
          <summary>关联法规（{{ relatedDocIdsText.split(",").filter(s => s.trim()).length }} 篇）</summary>
          <label class="field">
            <span>编辑关联编号，多个用逗号分隔。正文内可写 [依据：第一条] 跳转原文。</span>
            <input v-model="relatedDocIdsText" placeholder="24 位十六进制 doc_id，可留空">
          </label>
        </details>

        <label class="field">
          <span>解读正文（Markdown，禁用原生 HTML；条款引用示例：[依据：第一条]）</span>
          <textarea
            v-model="bodyMd"
            rows="10"
            class="tax-kb-textarea"
            placeholder="## 核心结论&#10;- 适用条件... [依据：第一条]"
          />
        </label>
      </template>

      <label class="tax-kb-checkbox">
        <input v-model="pinRelatedDocs" type="checkbox">
        <span>保存时一并钉选已缓存的关联政策原文（防止被 LRU 淘汰）</span>
      </label>

      <div class="actions">
        <button
          type="button"
          class="primary"
          :disabled="submitDisabled"
          :aria-busy="store.noteSaving"
          @click="onSubmit"
        >{{ store.noteSaving ? (isCompanyScope ? "保存中…" : "校验并保存中…") : (isEdit ? "保存修改" : (isCompanyScope ? "保存本公司笔记" : "校验零隐私并保存笔记")) }}</button>
        <button type="button" class="ghost" :disabled="store.noteSaving" @click="emit('close')">取消</button>
      </div>
    </div>
  </WsModal>
</template>
