<script setup lang="ts">
import { computed, ref } from "vue";
import type { Buyer, Mapping, Recommendation } from "../../api/costWorkbench";
import { mappingFields, mappingText, type Profile, type Stock, type Patch } from "../../api/invoicingDrafts";
import WsModal from "../WsModal.vue";
import { useDraft } from "./useDraft";

const props = defineProps<{profile:Profile; stock:Stock}>();
const {api,run,state,save} = useDraft();
const tax = ref(""), name = ref(""), key = ref("");
const mapping = ref<Partial<Mapping>>({});
const buyers = ref<Buyer[]>([]), codes = ref<Recommendation[]>([]);
const review = ref<{patch:Patch; result:Awaited<ReturnType<typeof api.previewProfile>>}>();
const valid = computed(()=> {
  const m = mapping.value;
  return (tax.value || key.value) && (!!tax.value === !!name.value) &&
    (!key.value || (/^[0-9]{19}$/.test(m.tax_code || "") && m.official_short_cat && m.tax_rate));
});
function selectItem() {
  codes.value = [];
  const old = props.profile.items[key.value];
  mapping.value = {tax_code:old?.tax_code,official_short_cat:old?.official_short_cat,tax_rate:old?.tax_rate};
}
function changeCode() {
  // A different code cannot inherit the previous category and tax rate.
  mapping.value.official_short_cat = "";
  mapping.value.tax_rate = "";
}
function preview() {
  const {pricing_date,source_revision} = props.stock;
  const patch:Patch = {pricing_date, source_revision, profile_revision:props.profile.revision,
    buyers:tax.value ? {[tax.value]:name.value} : {}, items:key.value ? {[key.value]:{...mapping.value}} : {}};
  void run(async()=>{ review.value = {patch,result:await api.previewProfile(patch)}; });
}
function confirm() {
  const r = review.value!;
  review.value = undefined;
  void save(r.patch,r.result.preview_hash);
}
</script>
<template>
  <details>
    <summary>本公司开票核准档案 · 版本 {{ profile.revision }} · {{ Object.keys(profile.buyers).length }} 家购方 / {{ Object.keys(profile.items).length }} 个品目</summary>
    <div class="draft-block">
      <p>按税号和成本品目增量保存。永久改码须重新填写编码、官方简称与小数税率。推荐只填入草稿。</p>
      <div class="draft-actions">
        <button v-for="(buyer,id) in profile.buyers" :key="id" @click="tax=id; name=buyer">{{ buyer }} · {{ id }}</button>
        <button @click="run(async()=>{buyers=(await api.buyers(stock.pricing_date)).buyers})">查询历史购方</button>
        <button v-for="b in buyers" :key="b.buyer_tax_id || b.buyer_name" @click="tax=b.buyer_tax_id || ''; name=b.buyer_name">{{ b.buyer_name }} · {{ b.buyer_tax_id || '待填税号' }}</button>
      </div>
      <div class="draft-fields">
        <label>档案购方税号<input v-model="tax" @input="name=profile.buyers[tax] || ''" /></label>
        <label>档案购方名称<input v-model="name" /></label>
        <label>核准品目<select v-model="key" @change="selectItem">
          <option value="">不修改品目</option>
          <option v-for="r in stock.items" :key="r.key" :value="r.key">{{ r.name }} {{ r.spec }} · {{ r.unit }} {{ profile.items[r.key] ? '（已有档案）' : '' }}</option>
        </select></label>
      </div>
      <template v-if="key">
        <p>原档案 {{ mappingText(profile.items[key]) }}</p>
        <div class="draft-fields">
          <label v-for="(label,k) in mappingFields" :key="k">{{ label }}<input v-model="mapping[k]" @input="k==='tax_code' && changeCode()" /></label>
        </div>
        <div class="draft-actions">
          <button @click="run(async()=>{codes=(await api.codes(stock.pricing_date,key)).recommendations})">查询编码推荐</button>
          <button v-for="(c,i) in codes" :key="i" @click="mapping={tax_code:c.tax_code,official_short_cat:c.official_short_cat || '',tax_rate:c.tax_rate || ''}">
            {{ c.tax_code }} · {{ c.official_short_cat || '待补简称' }} · {{ c.tax_rate || '待补税率' }}
          </button>
        </div>
      </template>
      <div><button :disabled="!valid" @click="preview">预览档案变更</button></div>
    </div>
    <WsModal v-if="review" title="核对永久档案变更" @close="review=undefined">
      <div class="draft-block">
        <p class="overview-notice overview-notice--warn">保存后，原档案版本的未完成计划无法继续。当前未保存的选行和预演会清空。</p>
        <div v-if="tax">{{ tax }}<p>原名称 · {{ review.result.previous.buyers[tax] || '—' }}</p><p>新名称 · {{ review.result.profile.buyers[tax] }}</p></div>
        <div v-if="key">{{ stock.items.find(r=>r.key===key)?.name }} · {{ key }}
          <p>原映射 · {{ mappingText(review.result.previous.items[key]) }}</p>
          <p>新映射 · {{ mappingText(review.result.profile.items[key]) }}</p>
        </div>
        <div class="draft-actions"><button @click="review=undefined">取消</button>
          <button class="primary" :disabled="state.busy || !review.result.preview_hash" @click="confirm">确认保存档案</button>
        </div>
      </div>
    </WsModal>
  </details>
</template>
