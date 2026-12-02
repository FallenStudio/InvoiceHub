<script setup lang="ts">
import type { Company } from "../api/types";
import { useCompaniesStore } from "../stores/companies";
import { useModulesStore } from "../stores/modules";
import { useWorkspaceStore } from "../stores/workspace";

const emit = defineEmits<{ navigate: [path: string] }>();

const companiesStore = useCompaniesStore();
const workspace = useWorkspaceStore();
const modules = useModulesStore();

function presentSubdirCount(company: Company): { present: number; total: number } {
  const visible = company.subdirs.filter((item) => !item.hidden);
  return {
    present: visible.filter((item) => item.status === "present").length,
    total: visible.length,
  };
}

function openCompanyProfileSettings(company: Company): void {
  workspace.openCompanySection(company.id, "settings");
  emit("navigate", "/");
}

function openCompanyModule(company: Company, moduleId: "costs" | "bookkeeping"): void {
  modules.select(moduleId, { kind: "company", companyId: company.id });
  emit("navigate", moduleId === "costs" ? "/costs" : "/bookkeeping");
}
</script>

<template>
  <section class="settings-panel" aria-label="公司配置总览">
    <div class="settings-panel__head settings-panel__head--split">
      <div>
        <h3>公司配置总览</h3>
        <p>公司资料夹映射、纳税人身份、成本定价规则与做账模板均按公司独立保存；点击下方按钮直达对应公司的设置页。</p>
      </div>
      <button type="button" class="primary" @click="workspace.createOpen = true">添加公司资料夹</button>
    </div>

    <p v-if="companiesStore.error" class="banner banner--error" role="alert">读取公司列表失败：{{ companiesStore.error }}</p>

    <div v-if="!companiesStore.companies.length" class="settings-card">
      <div class="empty-state">
        <b>尚未登记公司资料夹</b>
        <span>点击右上角「添加公司资料夹」登记已有目录或新建标准工作区。</span>
      </div>
    </div>

    <div v-else class="settings-company-list">
      <article v-for="company in companiesStore.companies" :key="company.id" class="settings-card settings-company-card">
        <div class="settings-card__head settings-card__head--split">
          <div>
            <div class="settings-title-line">
              <h4>{{ company.name }}</h4>
              <span v-if="company.monitored" class="tag pill-ok">当前监控</span>
              <span class="tag" :class="company.taxpayer_periods.length ? '' : 'pill-warn'">
                {{ company.current_taxpayer_label || "纳税人身份未设" }}
              </span>
              <span v-if="company.root_status !== 'present'" class="tag tag--danger">文件夹路径不可用</span>
            </div>
            <p class="muted">
              资料目录已就绪 {{ presentSubdirCount(company).present }} / {{ presentSubdirCount(company).total }} 类
              <template v-if="company.taxpayer_periods.length"> · 已配置 {{ company.taxpayer_periods.length }} 段身份生效期</template>
            </p>
          </div>
        </div>

        <div class="actions">
          <button type="button" class="primary" @click="openCompanyProfileSettings(company)">公司档案与目录</button>
          <button type="button" @click="openCompanyModule(company, 'costs')">成本 V2 规则</button>
          <button type="button" @click="openCompanyModule(company, 'bookkeeping')">做账与凭证模板</button>
        </div>
      </article>
    </div>

    <p class="overview-notice">
      <span>为确保多公司数据严格隔离，此处仅提供状态总览与快捷跳转，不会跨公司覆盖规则或切换当前监控目录。</span>
    </p>
  </section>
</template>
