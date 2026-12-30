<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { request } from "../api/client";
import type { CompanyDetection, CompanySubdir } from "../api/types";
import { errorText } from "../format";

const props = defineProps<{
  root:string; detection?:CompanyDetection; current?:CompanySubdir[];
  draft?: Record<string, string>; disabled?: boolean;
}>();
const emit = defineEmits<{ choose: [key: string, candidate: string] }>();
interface Coverage {
  files:number; months:Record<string,number>; names:string[]; balanced?:boolean|null;
  statistics?:{file:string; period:string|null}[]; empty?:number; pdf?:number; receipts?:number; issues?:string[];
  statements?:number; unrecognized?:number;
}
const found = ref(props.detection);
const options = computed(() => (found.value?.subdirs ?? []).filter(d =>
  ["bank_flow_dir","input_deduction_dir"].includes(d.key) && d.candidates?.length));
const results = ref<Record<string,Coverage>>({});
const busy = ref(false), error = ref("");
let generation = 0;
// 设置页可能在原组件内切换映射。同名候选不能沿用前一家公司的月份与主体。
watch([() => props.root, () => props.detection?.plan_hash,
  () => JSON.stringify(props.current?.map(d => [d.key, d.relative_path]))], () => {
  ++generation;
  found.value = props.detection;
  results.value = {};
  busy.value = false;
  error.value = "";
});
async function check(key?:string,candidate?:string) {
  if (busy.value) return;
  const mine = ++generation;
  busy.value = true;
  error.value = "";
  try {
    if (!key || !candidate) {
      results.value = {};
      found.value = undefined;
      const result = await request<CompanyDetection>("/api/v1/companies/detect",{method:"POST",body:{root_dir:props.root}});
      if (mine === generation) found.value = result;
    } else {
      delete results.value[candidate];
      const result = await request<Coverage>("/api/v1/companies/source-coverage",{
        method:"POST",body:{root_dir:props.root,key,candidate},timeoutMs:120000});
      if (mine === generation) results.value[candidate] = result;
    }
  } catch (cause) { if (mine === generation) error.value = errorText(cause); }
  finally { if (mine === generation) busy.value = false; }
}
function current(key:string) {
  return (props.current ?? found.value?.subdirs)?.find(d => d.key === key)?.relative_path ?? "";
}
function canFill(key: string, name: string) {
  const candidate = name.toLowerCase();
  if (!props.current || !props.draft || props.draft[key] !== current(key) || current(key).toLowerCase() === candidate) return false;
  // 自定义目录须先走晋升流程，已有人工草稿也不由候选覆盖。
  return !props.current.some(d => {
    if (d.key === key) return d.hidden;
    if (d.location === "external") return false;
    const path = d.relative_path.toLowerCase();
    return path === candidate || path.startsWith(candidate + "/");
  });
}
function missingMonths(candidates:string[] | undefined, name:string) {
  const otherMonths = (candidates ?? []).flatMap(c => Object.keys(results.value[c]?.months ?? {}));
  return [...new Set(otherMonths)].filter(m => !(m in results.value[name]!.months)).sort().join("、");
}
</script>
<template>
  <div v-if="!detection || options.length" class="coverage">
    <button v-if="!detection" type="button" :disabled="busy" @click="check()">查找流水与抵扣候选目录</button>
    <small v-if="found">逐个检查候选目录可比较月份。流水按对账单，抵扣按 Excel 清单，统计 PDF 单列。检查不会更改绑定。</small>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="found && !options.length">未发现名称匹配的候选目录。</p>
    <div v-for="d in options" :key="d.key">
      <div v-for="name in d.candidates" :key="name" class="coverage-row">
        <button type="button" :disabled="busy" @click="check(d.key,name)">检查 {{ name }}</button>
        <strong v-if="current(d.key) === name"> {{ props.current ? "已保存" : "当前选择" }}</strong>
        <strong v-else-if="draft?.[d.key] === name"> 已填入，保存后生效</strong>
        <template v-for="r in [results[name]]" :key="name">
          <template v-if="r">
            {{ r.names.join('、') || '主体待核对' }} · {{ r.files }} 个候选文件
            <span v-if="r.statements != null"> · 对账单 {{ r.statements }} 份</span>
            <span v-if="r.balanced != null"> · 已识别流水余额校验{{ r.balanced ? '通过' : '有差异' }}</span>
            <strong v-if="r.unrecognized" class="check--failed"> · 未识别{{ d.key === 'bank_flow_dir' ? '文件' : '表格' }} {{ r.unrecognized }} 份，需核对</strong>
            <span v-if="r.receipts"> · 回单文件 {{ r.receipts }}</span>
            <span v-if="r.empty"> · 空表 {{ r.empty }}（属期未知）</span>
            <span v-if="r.pdf"> · PDF {{ r.pdf }}（不计入清单）</span>
            <div v-for="s in r.statistics" :key="s.file">{{ s.file }} · {{ s.period ? s.period+' 抵扣统计表' : '未识别单一统计属期' }}</div>
            <div>{{ Object.entries(r.months).sort().map(([m,n]) => m+' · '+n+' 笔').join('　') || '未识别到有效月份' }}</div>
            <div v-for="issue in r.issues" :key="issue">{{ issue }}</div>
            <strong v-if="missingMonths(d.candidates,name)" class="check--failed">其他已检查目录还覆盖 {{ missingMonths(d.candidates,name) }}</strong>
            <button v-if="Object.keys(r.months).length && canFill(d.key,name)" type="button"
              :disabled="busy || disabled" :aria-label="`将${name}填入${d.label}映射`"
              @click="emit('choose', d.key, name)">填入{{ d.label }}映射</button>
          </template>
        </template>
      </div>
    </div>
    <span v-if="busy" role="status">正在检查目录…</span>
  </div>
</template>
<style scoped>
.coverage { margin-block:10px; overflow-wrap:anywhere }
.coverage-row { padding:6px 0; border-bottom:1px solid var(--line) }
.coverage-row button { max-width:100%; white-space:normal; overflow-wrap:anywhere; }
</style>
