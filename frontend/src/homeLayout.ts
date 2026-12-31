// Pure UI layout & splitter geometry preferences for the Home Start workbench.
// Stored strictly in localStorage (never touches financial data or backend API contracts).

export type HomeLayoutMode = "tasks-left" | "calendar-left" | "stacked" | "embedded";

export interface HomeLayoutPrefs {
  layout: HomeLayoutMode;
  /** Preferred share of the task sheet in horizontal split modes (0..1), clamped at render time. */
  taskRatio: number;
  /** Whether the embedded Notion layout currently expands the full monthly calendar grid. */
  embeddedExpanded: boolean;
}

export interface HomeLayoutOption {
  id: HomeLayoutMode;
  label: string;
  hint: string;
}

export const HOME_LAYOUT_STORAGE_KEY = "invoicehub.home.layout.v1";
export const DEFAULT_TASK_RATIO = 0.58;
export const MIN_TASK_WIDTH = 400;
export const MIN_CAL_WIDTH = 344;
export const SPLITTER_WIDTH = 12;
export const MIN_SPLIT_CONTAINER_WIDTH = MIN_TASK_WIDTH + MIN_CAL_WIDTH + SPLITTER_WIDTH;

export const HOME_LAYOUT_OPTIONS: readonly HomeLayoutOption[] = [
  { id: "tasks-left", label: "待办在左", hint: "左待办 · 右日历，可拖分割线" },
  { id: "calendar-left", label: "日历在左", hint: "左日历 · 右待办，可拖分割线" },
  { id: "stacked", label: "上下排列", hint: "上日历 · 下待办，宽屏通栏阅读" },
  { id: "embedded", label: "周历嵌入", hint: "单栏文档流，内嵌紧凑周历条" },
];

const VALID_MODES = new Set<string>(HOME_LAYOUT_OPTIONS.map((item) => item.id));

export function isSplitLayout(mode: HomeLayoutMode): mode is "tasks-left" | "calendar-left" {
  return mode === "tasks-left" || mode === "calendar-left";
}

export function clampNumber(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  if (max < min) return min;
  return Math.min(max, Math.max(min, value));
}

export function defaultHomeLayoutPrefs(): HomeLayoutPrefs {
  return {
    layout: "tasks-left",
    taskRatio: DEFAULT_TASK_RATIO,
    embeddedExpanded: false,
  };
}

export function loadHomeLayoutPrefs(): HomeLayoutPrefs {
  const defaults = defaultHomeLayoutPrefs();
  try {
    const raw = globalThis.localStorage?.getItem(HOME_LAYOUT_STORAGE_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return defaults;
    const record = parsed as Record<string, unknown>;
    const layout = typeof record.layout === "string" && VALID_MODES.has(record.layout)
      ? (record.layout as HomeLayoutMode)
      : defaults.layout;
    const taskRatio = typeof record.taskRatio === "number" && Number.isFinite(record.taskRatio)
      ? clampNumber(record.taskRatio, 0.25, 0.8)
      : defaults.taskRatio;
    const embeddedExpanded = typeof record.embeddedExpanded === "boolean"
      ? record.embeddedExpanded
      : defaults.embeddedExpanded;
    return { layout, taskRatio, embeddedExpanded };
  } catch {
    return defaults;
  }
}

export function saveHomeLayoutPrefs(prefs: HomeLayoutPrefs): void {
  try {
    globalThis.localStorage?.setItem(
      HOME_LAYOUT_STORAGE_KEY,
      JSON.stringify({
        layout: VALID_MODES.has(prefs.layout) ? prefs.layout : "tasks-left",
        taskRatio: Math.round(clampNumber(prefs.taskRatio, 0.25, 0.8) * 1000) / 1000,
        embeddedExpanded: Boolean(prefs.embeddedExpanded),
      }),
    );
  } catch {
    // Private browsing or quota full: keep in-memory preference for this session.
  }
}

export interface SplitLayoutMetrics {
  canSplit: boolean;
  availablePx: number;
  taskPx: number;
  calPx: number;
  minRatio: number;
  maxRatio: number;
  effectiveRatio: number;
  taskPercent: number;
  calPercent: number;
}

/**
 * Compute safe pixel tracks for the 3-column horizontal split grid without mutating
 * the user's saved ratio when a window temporarily narrows or sidebar widens.
 */
export function computeSplitWidths(containerWidth: number, savedTaskRatio: number): SplitLayoutMetrics {
  const safeWidth = Number.isFinite(containerWidth) ? Math.floor(containerWidth) : 0;
  const availablePx = Math.max(0, safeWidth - SPLITTER_WIDTH);
  if (safeWidth < MIN_SPLIT_CONTAINER_WIDTH || availablePx < MIN_TASK_WIDTH + MIN_CAL_WIDTH) {
    const pct = Math.round(clampNumber(savedTaskRatio, 0.25, 0.8) * 100);
    return {
      canSplit: false,
      availablePx,
      taskPx: 0,
      calPx: 0,
      minRatio: 0.4,
      maxRatio: 0.7,
      effectiveRatio: savedTaskRatio,
      taskPercent: pct,
      calPercent: 100 - pct,
    };
  }
  const maxTaskPx = availablePx - MIN_CAL_WIDTH;
  const taskPx = Math.round(clampNumber(availablePx * savedTaskRatio, MIN_TASK_WIDTH, maxTaskPx));
  const calPx = availablePx - taskPx;
  const minRatio = MIN_TASK_WIDTH / availablePx;
  const maxRatio = maxTaskPx / availablePx;
  const effectiveRatio = taskPx / availablePx;
  const taskPercent = Math.round(effectiveRatio * 100);
  return {
    canSplit: true,
    availablePx,
    taskPx,
    calPx,
    minRatio,
    maxRatio,
    effectiveRatio,
    taskPercent,
    calPercent: 100 - taskPercent,
  };
}

/**
 * Convert a physical horizontal drag delta (positive = right) into the clamped taskRatio.
 * In "calendar-left" mirror mode, dragging right expands the left calendar and shrinks tasks.
 */
export function ratioAfterPhysicalDelta(
  mode: "tasks-left" | "calendar-left",
  containerWidth: number,
  startTaskPx: number,
  deltaX: number,
): number {
  const availablePx = Math.max(MIN_TASK_WIDTH + MIN_CAL_WIDTH, Math.floor(containerWidth) - SPLITTER_WIDTH);
  const signedDelta = mode === "tasks-left" ? deltaX : -deltaX;
  const nextTaskPx = clampNumber(startTaskPx + signedDelta, MIN_TASK_WIDTH, availablePx - MIN_CAL_WIDTH);
  return nextTaskPx / availablePx;
}
