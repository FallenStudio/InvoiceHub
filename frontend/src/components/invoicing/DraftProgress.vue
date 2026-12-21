<script setup lang="ts">
import { ref, watch } from "vue";
import { states, type Actual, type ActualLine, type Detail } from "../../api/invoicingDrafts";
import WsModal from "../WsModal.vue";
import PlanTable from "./PlanTable.vue";
import { useDraft } from "./useDraft";

const {detail:d} = defineProps<{detail:Detail}>();
const emit = defineEmits<{costs:[]}>();
const {state,advance,api} = useDraft();
const evidence = ref<Awaited<ReturnType<typeof api.candidates>>["items"]>();
const lookupError = ref("");
async function lookup() {
  try {
    const result = await api.candidates(d.plan_hash);
    if (result.company_id!==d.plan.company_id || result.plan_hash!==d.plan_hash || !Array.isArray(result.items)) throw Error();
    evidence.value = result.items;
  } catch { lookupError.value = "销项暂不可核对，请更新汇总后重读计划。"; }
}
// Unknown writes may only recover the original plan. Do not start a
// separate sales read until that recovery has been acknowledged.
watch(()=>state.locked, locked=>{ if (!locked) void lookup(); },{immediate:true});
const review = ref(false);
const number = ref(""), date = ref(d.plan.pricing_date), json = ref("");
const fields = {name:"*简称*品名",spec:"规格",unit:"单位",tax_code:"税收编码",tax_rate:"小数税率",
  quantity:"数量",unit_price:"单价",amount:"金额",tax_amount:"税额"};
const actual = ref<Actual>({buyer_name:"",buyer_tax_id:"",invoice_type:"",price_mode:"",total_with_tax:"",
  lines:d.plan.lines.map(()=>({name:"",spec:"",unit:"",tax_code:"",tax_rate:"",quantity:"",unit_price:"",amount:"",tax_amount:""}))});
function fill() {
  try {
    const value:unknown = JSON.parse(json.value);
    // Only the exact read-back schema can replace the form. Never coerce a
    // numeric tax code or an imprecise JSON number into decimal text.
    const strings = (row:Record<string,unknown>,keys:string[])=>row && Object.keys(row).length===keys.length &&
      keys.every(k=>typeof row[k]==="string");
    const v = value as Actual;
    const {lines,...head} = v;
    if (!strings(head,["buyer_name","buyer_tax_id","invoice_type","price_mode","total_with_tax"]) ||
        !Array.isArray(lines) || lines.length!==d.plan.lines.length ||
        !lines.every((r:ActualLine)=>strings({...r},Object.keys(fields))) ||
        !["special","ordinary"].includes(v.invoice_type) || !["tax_inclusive","tax_exclusive"].includes(v.price_mode)) throw Error();
    actual.value = v;
    json.value = "";
    state.error = "";
  } catch { state.error = "回采 JSON 不符合 actual 字段或行数要求，所有数值请使用十进制文本。"; }
}
function send() {
  const data:Actual = JSON.parse(JSON.stringify(actual.value));
  if (d.status==="planned") void advance(d.plan_hash,{action:"verify",actual:data});
  else if (d.status==="verified") void advance(d.plan_hash,{action:"stage",issued:{invoice_date:date.value,invoice_number:number.value,actual:data}});
}
function openCosts() {
  // The cost module may already be cached with the old estimate.
  window.dispatchEvent(new CustomEvent("workspace:company-refreshed",{detail:{companyId:d.plan.company_id}}));
  emit("costs");
}
function confirm() {
  review.value = false;
  if (d.status==="staged" && d.stage_hash) void advance(d.plan_hash,{action:"confirm",stage_hash:d.stage_hash,confirm:true});
}
</script>
<template>
  <div class="draft-block">
    <h3>{{ states[d.status] }} · {{ d.status==='planned'?'2 · 草稿读回':d.status==='verified'?'3 · 实票回采':'4 · 成本核销' }}</h3>
    <span class="draft-id">计划 {{ d.plan_hash }}</span>
    <PlanTable :plan="d.plan" />
    <section v-if="!state.locked" aria-label="销项核销提示">
      <h4>销项核销提示</h4>
      <p v-if="lookupError">{{ lookupError }}</p>
      <p v-else-if="!evidence">正在查找销项实票…</p>
      <p v-else-if="!evidence.length">当前汇总中未见{{ d.stage ? '同票号' : '同日同购方' }}实票。请另核开具状态。</p>
      <template v-else>
        <strong>发现已入汇总的实票，请勿重复开具或预留。税号与编码请核对原件。</strong>
        <article v-for="t in evidence" :key="t.number">
          <b>{{ t.number }} · {{ t.date }} · {{ t.buyer }}</b>
          <p v-for="(line,i) in t.lines" :key="i">{{ line.内部项目名称 }} {{ line.规格型号 }} · {{ line.数量 }} {{ line.单位 }} · 除税 {{ line['金额(除税)'] }} · 税额 {{ line.税金 }}</p>
          <p :class="{blocked:t.differences.length}">{{ t.differences.length ? '暂停核销，请核对 '+t.differences.join('、') : '可比字段相符，请到成本分析复核核销状态' }}</p>
        </article>
        <button @click="openCosts">核对成本台账</button>
      </template>
    </section>
    <template v-if="d.stage">
      <p class="overview-notice">{{ d.receipt ? '已写入成本预估与回执，实票入库后请核对销项。' : '实票已暂存，尚未写入成本台账。' }}</p>
      <span class="draft-id">票号 {{ d.stage.invoice_number }} · {{ d.stage.invoice_date }}<br />暂存标识 {{ d.stage_hash }}</span>
      <div class="overview-table-wrap">
        <table class="grid" aria-label="含税单价核对表">
          <thead><tr><th>实开品名</th><th class="num">核对数量</th><th class="num">金额</th><th class="num">税额</th><th class="num">含税单价</th></tr></thead>
          <tbody><tr v-for="(r,i) in d.stage.actual.lines" :key="i">
            <td>{{ r.name }} {{ r.spec }}</td><td class="num">{{ r.quantity }} {{ r.unit }}</td>
            <td class="num">{{ r.amount }}</td><td class="num">{{ r.tax_amount }}</td><td class="num">{{ d.stage.gross_unit_prices[i] }}</td>
          </tr></tbody>
        </table>
      </div>
      <div v-if="d.receipt">
        <p v-for="r in d.plan.lines" :key="r.key">回执数量 · {{ r.item_name }} {{ r.spec }} · {{ d.receipt.quantities[r.key] }} {{ r.unit }}</p>
      </div>
      <strong>实开价税合计 {{ d.stage.actual.total_with_tax }}</strong>
      <div><button v-if="d.receipt" @click="openCosts">前往成本分析核对</button>
        <button v-else class="primary" @click="review=true">核对回写数量</button></div>
      <WsModal v-if="review" title="确认回写成本核销" @close="review=false">
        <div class="draft-block">
          <p class="draft-id">票号 {{ d.stage.invoice_number }}<br />暂存标识 {{ d.stage_hash }}</p>
          <p>以下本票数量将与回执一并写入本公司 COST-08 预估。</p>
          <strong v-for="r in d.plan.lines" :key="r.key">{{ r.item_name }} {{ r.spec }} · {{ r.quantity }} {{ r.unit }}</strong>
          <div class="draft-actions"><button @click="review=false">取消</button>
            <button class="primary" :disabled="state.busy || !!state.locked" @click="confirm">确认回写成本</button></div>
        </div>
      </WsModal>
    </template>
    <template v-else>
      <template v-if="d.status==='verified'">
        <strong class="overview-notice overview-notice--warn">草稿已核对通过，请由人工在电子税务局核对并正式开具，开具后再回来填报实票回采</strong>
        <div class="draft-actions">
          <label>20 位发票号码<input v-model="number" inputmode="numeric" maxlength="20" /></label>
          <label>实开日期（与计划同日）<input v-model="date" type="date" /></label>
          <button v-if="state.verified" @click="actual=JSON.parse(JSON.stringify(state.verified))">带入已核对数据</button>
          <span v-else>服务端仅保留核对摘要，请重新填报实票字段。</span>
        </div>
      </template>
      <p>按票面顺序填写。*简称*品名须逐字相等，逐行税额须精确相等。实开数量须与计划完全一致。</p>
      <details><summary>粘贴只读回采 JSON</summary>
        <textarea v-model="json" aria-label="回采 JSON" rows="4" placeholder="粘贴 actual 对象，含购方、票种、口径、价税合计与 lines" />
        <button @click="fill">填入表单</button>
      </details>
      <div class="draft-fields">
        <label>实际购方名称<input v-model="actual.buyer_name" /></label>
        <label>实际购方税号<input v-model="actual.buyer_tax_id" /></label>
        <label>实际票种<select v-model="actual.invoice_type"><option value="">请选择</option><option value="special">专票</option><option value="ordinary">普票</option></select></label>
        <label>实际单价口径<select v-model="actual.price_mode"><option value="">请选择</option><option value="tax_exclusive">除税</option><option value="tax_inclusive">含税</option></select></label>
        <label>实际价税合计<input v-model="actual.total_with_tax" /></label>
      </div>
      <div v-for="(row,i) in actual.lines" :key="i" class="draft-row">
        <strong>第 {{ i+1 }} 行 · {{ d.plan.lines[i]?.item_name }}</strong>
        <div class="draft-fields"><label v-for="(label,k) in fields" :key="k">{{ label }}<input v-model="row[k]" /></label></div>
      </div>
      <p v-if="state.error" class="blocked">{{ state.error }}</p>
      <div><button v-if="d.status==='planned'" class="primary" @click="send">核对草稿读回</button>
        <button v-else class="primary" :disabled="!/^\d{20}$/.test(number) || date!==d.plan.pricing_date" @click="send">暂存实票回采</button></div>
    </template>
  </div>
</template>
