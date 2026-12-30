// User-configurable workspace body font family and size preferences.
// Persisted purely in browser localStorage so changing typography never mutates
// business data or backend contracts, and applied synchronously before Vue mounts
// to avoid a flash of unstyled text.

export type BodyFontPreset = "default" | "sans" | "rounded" | "serif";
export type BodyFontSize = 13 | 14 | 15 | 16;

export interface TypographyPreferences {
  preset: BodyFontPreset;
  customFont: string;
  size: BodyFontSize;
}

export const TYPOGRAPHY_STORAGE_KEY = "invoicehub.typography.v1";

export const DEFAULT_BODY_FONT_STACK =
  '"Segoe UI", -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", Arial, sans-serif';

export const BODY_FONT_PRESETS: readonly {
  id: BodyFontPreset;
  label: string;
  description: string;
  stack: string;
}[] = [
  {
    id: "default",
    label: "默认系统体",
    description: "贴合当前操作系统的默认清晰无衬线字体",
    stack: DEFAULT_BODY_FONT_STACK,
  },
  {
    id: "sans",
    label: "苹方 / 雅黑",
    description: "中文界面清晰耐看，适合长时间审票对账",
    stack: '"PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Segoe UI", Arial, sans-serif',
  },
  {
    id: "rounded",
    label: "柔和圆体",
    description: "笔画更温润柔和，减轻密集表格视觉疲劳",
    stack: '"SF Pro Rounded", "Hiragino Maru Gothic ProN", "Yuanti SC", "Microsoft YaHei UI", "PingFang SC", sans-serif',
  },
  {
    id: "serif",
    label: "清晰宋体",
    description: "纸面台账阅读质感，对比分明",
    stack: '"Songti SC", "Noto Serif CJK SC", "Source Han Serif SC", "SimSun", Georgia, serif',
  },
];

export const BODY_FONT_SIZES: readonly { value: BodyFontSize; label: string }[] = [
  { value: 13, label: "紧凑 13px" },
  { value: 14, label: "标准 14px" },
  { value: 15, label: "舒适 15px" },
  { value: 16, label: "大字 16px" },
];

const VALID_PRESETS = new Set<string>(BODY_FONT_PRESETS.map((item) => item.id));
const VALID_SIZES = new Set<number>(BODY_FONT_SIZES.map((item) => item.value));

export function sanitizeCustomFontName(raw: unknown): string {
  if (typeof raw !== "string") return "";
  // Strip CSS-breaking characters while keeping standard Latin/CJK font family names.
  return raw.replace(/["'`;{}<>\\]/g, "").trim().slice(0, 64);
}

export function normalizeTypographyPreferences(raw: unknown): TypographyPreferences {
  const source = raw && typeof raw === "object" && !Array.isArray(raw) ? (raw as Record<string, unknown>) : {};
  const preset = typeof source.preset === "string" && VALID_PRESETS.has(source.preset)
    ? (source.preset as BodyFontPreset)
    : "default";
  const numericSize = Number(source.size);
  const size = VALID_SIZES.has(numericSize) ? (numericSize as BodyFontSize) : 14;
  const customFont = sanitizeCustomFontName(source.customFont);
  return { preset, customFont, size };
}

export function loadTypographyPreferences(): TypographyPreferences {
  try {
    const raw = globalThis.localStorage?.getItem(TYPOGRAPHY_STORAGE_KEY);
    if (!raw) return { preset: "default", customFont: "", size: 14 };
    return normalizeTypographyPreferences(JSON.parse(raw));
  } catch {
    return { preset: "default", customFont: "", size: 14 };
  }
}

export function saveTypographyPreferences(prefs: TypographyPreferences): TypographyPreferences {
  const normalized = normalizeTypographyPreferences(prefs);
  try {
    globalThis.localStorage?.setItem(TYPOGRAPHY_STORAGE_KEY, JSON.stringify(normalized));
  } catch {
    // Private browsing or quota errors degrade cleanly to session-only typography.
  }
  applyTypographyPreferences(normalized);
  return normalized;
}

export function resolveBodyFontStack(prefs: TypographyPreferences): string {
  const presetEntry = BODY_FONT_PRESETS.find((item) => item.id === prefs.preset) ?? BODY_FONT_PRESETS[0]!;
  const custom = sanitizeCustomFontName(prefs.customFont);
  if (!custom) return presetEntry.stack;
  return `"${custom}", ${presetEntry.stack}`;
}

export function applyTypographyPreferences(prefs: TypographyPreferences): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  const normalized = normalizeTypographyPreferences(prefs);
  const stack = resolveBodyFontStack(normalized);
  root.style.setProperty("--ws-font-family", stack);
  root.style.setProperty("--ws-font-size", `${normalized.size}px`);
  root.dataset.bodyFontPreset = normalized.preset;
  root.dataset.bodyFontSize = String(normalized.size);
}
