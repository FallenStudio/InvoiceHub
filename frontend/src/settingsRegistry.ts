// Declarative Settings Registry (SETTINGS_ARCHITECTURE_DESIGN.md §6).
// Centralises all 15 settings categories with scope metadata and search keywords
// so sidebar rendering, keyword filtering, hash parsing, and keyboard navigation
// share a single source of truth.

export type SettingsGroupId = "general" | "business" | "connect" | "system";

export type SettingsSectionId =
  | "overview"
  | "appearance"
  | "preferences"
  | "paths"
  | "tags"
  | "documents"
  | "temporary"
  | "companies"
  | "ocr"
  | "sources"
  | "tax-kb"
  | "agent"
  | "runtime"
  | "diagnostics"
  | "about";

export type SettingsScope = "global" | "device_ui" | "company_index";

export interface SettingsSectionMeta {
  id: SettingsSectionId;
  label: string;
  group: SettingsGroupId;
  scope: SettingsScope;
  description: string;
  keywords: ReadonlyArray<string>;
  capabilityKey?: string;
}

export interface SettingsGroupMeta {
  id: SettingsGroupId;
  label: string;
  items: ReadonlyArray<SettingsSectionMeta>;
}

export const SETTINGS_REGISTRY_GROUPS: ReadonlyArray<SettingsGroupMeta> = [
  {
    id: "general",
    label: "常规与界面",
    items: [
      {
        id: "overview",
        label: "概览",
        group: "general",
        scope: "global",
        description: "目录、监控、公司、OCR、Agent 与软件版本总览",
        keywords: ["概览", "状态", "摘要", "总览", "overview", "home", "dashboard"],
      },
      {
        id: "appearance",
        label: "外观与图标",
        group: "general",
        scope: "global",
        description: "浅色/深色主题、装饰皮肤导入与应用图标切换",
        keywords: ["外观", "皮肤", "主题", "深色", "浅色", "图标", "dark", "skin", "icon", "zip", "ink-pulse", "animal-island"],
      },
      {
        id: "preferences",
        label: "界面与偏好",
        group: "general",
        scope: "device_ui",
        description: "启动界面、关闭行为、长路径展示、吸底横向滚动条与工作区隐藏列重置",
        keywords: ["偏好", "界面", "滚动条", "横向滚动条", "长路径", "关闭", "启动", "隐藏列", "侧栏", "快捷键", "打印", "preferences", "scroll"],
      },
    ],
  },
  {
    id: "business",
    label: "业务与数据",
    items: [
      {
        id: "paths",
        label: "发票目录",
        group: "business",
        scope: "global",
        description: "当前活动监控目录、最近目录与批量重命名发票文件",
        keywords: ["发票目录", "监控目录", "路径", "watch_dir", "重命名", "文件夹", "paths"],
      },
      {
        id: "tags",
        label: "标签管理",
        group: "business",
        scope: "global",
        description: "全局发票标签名称、配色与批量管理",
        keywords: ["标签", "颜色", "分类", "tag", "tags"],
      },
      {
        id: "documents",
        label: "单据设置",
        group: "business",
        scope: "global",
        description: "开具发票目录与入库单/出库单默认抬头字段",
        keywords: ["单据", "入库单", "出库单", "开具发票", "默认信息", "documents"],
      },
      {
        id: "temporary",
        label: "临时识别",
        group: "business",
        scope: "global",
        description: "零散发票临时识别批次上限与自动打开选项",
        keywords: ["临时识别", "零散发票", "批次", "temporary"],
      },
      {
        id: "companies",
        label: "公司配置总览",
        group: "business",
        scope: "company_index",
        description: "各公司档案、子目录映射、纳税人身份与成本/做账规则快捷入口",
        keywords: ["公司", "档案", "纳税人", "一般纳税人", "小规模", "目录映射", "规则", "companies"],
      },
    ],
  },
  {
    id: "connect",
    label: "连接与识别",
    items: [
      {
        id: "ocr",
        label: "OCR 识别",
        group: "connect",
        scope: "global",
        description: "PaddleOCR 官方 API 或自建服务配置、云端授权与候选目录",
        keywords: ["ocr", "识别", "paddle", "paddleocr", "token", "令牌", "api", "扫描", "社保"],
      },
      {
        id: "sources",
        label: "服务器与缓存",
        group: "connect",
        scope: "global",
        description: "SMB/SFTP 只读服务器来源、离线副本缓存预算与凭据管理",
        keywords: ["服务器", "smb", "sftp", "ssh", "共享", "缓存", "凭据", "密码", "私钥", "游标", "sources", "cache"],
      },
      {
        id: "tax-kb",
        label: "税务知识库",
        group: "connect",
        scope: "global",
        description: "公开税务政策与 12366 问答的联网策略、LRU 缓存配额与官方源探测",
        keywords: ["税务", "知识库", "政策", "法规", "12366", "缓存", "lru", "钉选", "离线", "种子", "tax", "tax-kb"],
      },
      {
        id: "agent",
        label: "Agent 与 MCP",
        group: "connect",
        scope: "global",
        description: "本机只读 MCP 网关配对、客户端一键配置适配器、授权规则与权限模拟",
        keywords: [
          "agent",
          "mcp",
          "配对",
          "配对码",
          "令牌",
          "token",
          "workbuddy",
          "chatgpt",
          "codex",
          "claude",
          "适配器",
          "规则",
          "权限",
          "脱敏",
          "审批",
          "活动",
          "审计",
          "stdio",
          "l0",
          "网关",
        ],
        capabilityKey: "agent_gateway",
      },
    ],
  },
  {
    id: "system",
    label: "系统与关于",
    items: [
      {
        id: "runtime",
        label: "运行与监控",
        group: "system",
        scope: "global",
        description: "独立监控进程启停、同步状态与关闭 WebUI 行为",
        keywords: ["运行", "监控", "守护进程", "同步", "关闭", "monitor", "runtime", "bridge"],
      },
      {
        id: "diagnostics",
        label: "诊断与支持",
        group: "system",
        scope: "global",
        description: "配置健康检查、诊断摘要、高级后台页与脱敏支持包导出",
        keywords: ["诊断", "支持包", "日志", "健康检查", "排障", "diagnostics", "support"],
      },
      {
        id: "about",
        label: "关于与更新",
        group: "system",
        scope: "global",
        description: "软件版本、更新检查、更新日志、问题反馈、支持开源、隐私政策、公开数据来源与致谢免责",
        keywords: ["关于", "更新", "版本", "反馈", "支持", "打赏", "赞赏", "咖啡", "隐私", "致谢", "许可", "数据来源", "免责声明", "免责", "about", "update", "sponsor", "coffee", "disclaimer"],
      },
    ],
  },
];

export const SETTINGS_REGISTRY_SECTIONS: ReadonlyArray<SettingsSectionMeta> = SETTINGS_REGISTRY_GROUPS.flatMap(
  (group) => group.items,
);

export function matchesSettingsSection(
  section: SettingsSectionMeta,
  rawQuery: string,
  groupLabel = "",
): boolean {
  const tokens = rawQuery
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);
  if (!tokens.length) return true;
  const haystack = [
    section.id,
    section.label,
    section.description,
    groupLabel,
    ...section.keywords,
  ]
    .join(" ")
    .toLowerCase();
  return tokens.every((token) => haystack.includes(token));
}

export function filterSettingsGroups(rawQuery: string): SettingsGroupMeta[] {
  if (!rawQuery.trim()) {
    return SETTINGS_REGISTRY_GROUPS.map((group) => ({ ...group, items: [...group.items] }));
  }
  const result: SettingsGroupMeta[] = [];
  for (const group of SETTINGS_REGISTRY_GROUPS) {
    const matched = group.items.filter((item) => matchesSettingsSection(item, rawQuery, group.label));
    if (matched.length) {
      result.push({ ...group, items: matched });
    }
  }
  return result;
}
