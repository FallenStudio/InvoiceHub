<script setup lang="ts">
import { computed, ref } from "vue";
import { request } from "../api/client";
import type { CompanyDetection, CompanySubdir } from "../api/types";
import { errorText } from "../format";

const props = defineProps<{ root:string; detection?:CompanyDetection; current?:CompanySubdir[] }>();
interface Coverage {
  files:number; months:Record<string,number>; names:string[]; balanced?:boolean|null;
  statistics?:{file:string; period:string|null}[]; empty?:number; pdf?:number; receipts?:number; issues?:string[];
}
const found = ref(props.detection);
const options = computed(() => (found.value?.subdirs ?? []).filter(d =>
  ["bank_flow_dir","input_deduction_dir"].includes(d.key) && d.candidates?.length));
const results = ref<Record<string,Coverage>>({});
const busy = ref(false), error = ref("");
async function check(key?:string,candidate?:string) {
  busy.value = true;
  error.value = "";
  try {
    if (!key || !candidate) {
      results.value = {};
      found.value = await request<CompanyDetection>("/api/v1/companies/detect",{method:"POST",body:{root_dir:props.root}});
    } else {
      delete results.value[candidate];
      results.value[candidate] = await request<Coverage>("/api/v1/companies/source-coverage",{
        method:"POST",body:{root_dir:props.root,key,candidate},timeoutMs:120000});
    }
  } catch (cause) { error.value = errorText(cause); }
  finally { busy.value = false; }
}
function current(key:string) {
  return (props.current ?? found.value?.subdirs)?.find(d => d.key === key)?.relative_path ?? "";
}
function lost(key:string,name:string) {
  const base = results.value[current(key)], alternative = results.value[name];
  if (!base || !alternative) return "";
  return Object.keys(base.months).filter(m => !(m in alternative.months)).join("、");
}
</script>
<template>
  <div v-if="!detection || options.length" class="coverage">
    <button v-if="!detection" type="button" :disabled="busy" @click="check()">查找流水与抵扣候选目录</button>
    <small v-if="found"> 仅检查所选目录，不更改绑定。流水按 PDF 或已确认版式，抵扣按 Excel 清单，统计 PDF 单列。请核对主体。</small>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="found && !options.length">未发现名称匹配的候选目录。</p>
    <div v-for="d in options" :key="d.key">
      <div v-for="name in d.candidates" :key="name" class="coverage-row">
        <button type="button" :disabled="busy" @click="check(d.key,name)">检查 {{ name }}</button>
        <strong v-if="current(d.key) === name"> 当前选择</strong>
        <template v-for="r in [results[name]]" :key="name">
          <template v-if="r">
            {{ r.names.join('、') || '主体待核对' }} · {{ r.files }} 个候选文件
            <span v-if="r.balanced != null"> · 余额校验{{ r.balanced ? '通过' : '有差异' }}</span>
            <span v-if="r.receipts"> · 回单文件 {{ r.receipts }}</span>
            <span v-if="r.empty"> · 空表 {{ r.empty }}（属期未知）</span>
            <span v-if="r.pdf"> · PDF {{ r.pdf }}（不计入清单）</span>
            <div v-for="s in r.statistics" :key="s.file">{{ s.file }} · {{ s.period ? s.period+' 抵扣统计表' : '未识别单一统计属期' }}</div>
            <div>{{ Object.entries(r.months).sort().map(([m,n]) => m+' · '+n+' 笔').join('　') || '未识别到有效月份' }}</div>
            <div v-for="issue in r.issues" :key="issue">{{ issue }}</div>
            <strong v-if="lost(d.key,name)" class="check--failed">切换后以下月份缺少覆盖 {{ lost(d.key,name) }}</strong>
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
</style>
