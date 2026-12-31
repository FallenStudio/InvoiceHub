import { computed, nextTick, ref } from "vue";
import {
  CORE_JOURNEY_STEPS,
  GUIDE_MODULE_MAP,
  type GuideModuleId,
  type GuideTourStep,
} from "../guides/guideRegistry";
import { findVisibleGuideAnchor, hasUnsafeGuideNavigationState } from "../guides/guideContext";

const STORAGE_KEY = "invoicehub.guide.v1";

interface GuidePrefs {
  seenAtlas: boolean;
  completedModules: string[];
}

export interface GuideSession {
  companyId: string | null;
  contextGeneration: number;
  sourceKey: string | null;
  originPath: string;
  originTabId: string | null;
}

export interface GuideNavigator {
  navigate: (path: string, section?: "overview" | "directories" | "ledger" | "projects") => Promise<void> | void;
  getContext: () => {
    companyId: string | null;
    contextGeneration: number;
    sourceKey: string | null;
    path: string;
    tabId: string | null;
    hasCompanies: boolean;
    companyRemoteOnly: boolean;
  };
}

function loadPrefs(): GuidePrefs {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { seenAtlas: false, completedModules: [] };
    const parsed = JSON.parse(raw) as Partial<GuidePrefs>;
    return {
      seenAtlas: Boolean(parsed.seenAtlas),
      completedModules: Array.isArray(parsed.completedModules)
        ? parsed.completedModules.filter((v): v is string => typeof v === "string").slice(0, 32)
        : [],
    };
  } catch {
    return { seenAtlas: false, completedModules: [] };
  }
}

function savePrefs(prefs: GuidePrefs): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
  } catch {
    // Ignore storage quota or private-mode restrictions.
  }
}

// Module-level reactive singleton so App, VisualAtlas, SpotlightTour, and inline guides
// stay synchronized without adding extra Pinia boilerplate or backend state.
const prefs = ref<GuidePrefs>(loadPrefs());
const atlasOpen = ref(false);
const atlasModuleId = ref<GuideModuleId>("overview");
const tourActive = ref(false);
const tourMode = ref<"core" | "module">("core");
const tourSteps = ref<ReadonlyArray<GuideTourStep>>([]);
const tourIndex = ref(0);
const tourDegradedReason = ref("");
const session = ref<GuideSession | null>(null);
const anchorTick = ref(0);
let navigatorImpl: GuideNavigator | null = null;
let returnFocusEl: HTMLElement | null = null;

const currentStep = computed<GuideTourStep | null>(() =>
  tourActive.value ? (tourSteps.value[tourIndex.value] ?? null) : null,
);

function markModuleVisited(moduleId: GuideModuleId): void {
  if (!prefs.value.completedModules.includes(moduleId)) {
    prefs.value = {
      ...prefs.value,
      seenAtlas: true,
      completedModules: [...prefs.value.completedModules, moduleId],
    };
    savePrefs(prefs.value);
  } else if (!prefs.value.seenAtlas) {
    prefs.value = { ...prefs.value, seenAtlas: true };
    savePrefs(prefs.value);
  }
}

function bindGuideNavigator(nav: GuideNavigator | null): void {
  navigatorImpl = nav;
}

function openAtlas(moduleId?: GuideModuleId): void {
  if (typeof document !== "undefined" && !atlasOpen.value && !tourActive.value) {
    returnFocusEl = document.activeElement as HTMLElement | null;
  }
  tourActive.value = false;
  tourDegradedReason.value = "";
  if (moduleId && GUIDE_MODULE_MAP[moduleId]) {
    atlasModuleId.value = moduleId;
  }
  atlasOpen.value = true;
  if (!prefs.value.seenAtlas) {
    prefs.value = { ...prefs.value, seenAtlas: true };
    savePrefs(prefs.value);
  }
}

function closeAtlas(restoreFocus = true): void {
  if (!atlasOpen.value) return;
  atlasOpen.value = false;
  if (restoreFocus && returnFocusEl && document.contains(returnFocusEl)) {
    const target = returnFocusEl;
    returnFocusEl = null;
    void nextTick(() => target.focus());
  } else {
    returnFocusEl = null;
  }
}

async function prepareStep(step: GuideTourStep, allowNavigate: boolean): Promise<void> {
  tourDegradedReason.value = "";
  const ctx = navigatorImpl?.getContext();

  // Never auto-select a company when multiple companies are waiting at the chooser wall.
  if (step.requiresCompany && !ctx?.companyId) {
    tourDegradedReason.value = ctx?.hasCompanies
      ? "尚未选择公司，以下先以示意图展示该步骤；选定公司后可切回实景高亮。"
      : "当前尚未添加公司资料夹，以下先以示意图展示操作路径。";
    anchorTick.value += 1;
    return;
  }

  if (step.requiresLocal && ctx?.companyRemoteOnly) {
    tourDegradedReason.value = "当前公司已绑定只读服务器来源，本地写入操作不适用，以下以示意图说明。";
    anchorTick.value += 1;
    return;
  }

  // If the target DOM anchor is already visible on screen, stay put without navigating.
  const existing = findVisibleGuideAnchor(step.anchor);
  if (existing) {
    anchorTick.value += 1;
    return;
  }

  if (!allowNavigate || !navigatorImpl) {
    tourDegradedReason.value = "当前视口暂未展开此区域，以下以示意图展示对应位置。";
    anchorTick.value += 1;
    return;
  }

  // Draft & modal safety guard: never navigate away when an unsaved edit or dialog is open.
  if (hasUnsafeGuideNavigationState()) {
    tourDegradedReason.value = "检测到当前页有打开的弹窗或未保存输入，已保持原页不动并以示意图继续导览。";
    anchorTick.value += 1;
    return;
  }

  await navigatorImpl.navigate(step.routePath, step.companySection);
  await nextTick();
  // Give keep-alive / async mounted panels one frame to appear before deciding fallback.
  await new Promise<void>((resolve) => setTimeout(resolve, 60));
  if (!findVisibleGuideAnchor(step.anchor)) {
    tourDegradedReason.value = "当前视图下该区域未就绪，已切换为示意图继续说明。";
  }
  anchorTick.value += 1;
}

async function startTour(mode: "core" | "module", moduleId?: GuideModuleId): Promise<void> {
  const steps = mode === "core"
    ? CORE_JOURNEY_STEPS
    : (GUIDE_MODULE_MAP[moduleId ?? atlasModuleId.value]?.tourSteps ?? []);
  if (!steps.length) return;
  if (typeof document !== "undefined" && !atlasOpen.value && !tourActive.value) {
    returnFocusEl = document.activeElement as HTMLElement | null;
  }
  atlasOpen.value = false;
  await nextTick();
  const ctx = navigatorImpl?.getContext();
  session.value = {
    companyId: ctx?.companyId ?? null,
    contextGeneration: ctx?.contextGeneration ?? 0,
    sourceKey: ctx?.sourceKey ?? null,
    originPath: ctx?.path ?? "/",
    originTabId: ctx?.tabId ?? null,
  };
  tourMode.value = mode;
  tourSteps.value = steps;
  tourIndex.value = 0;
  tourActive.value = true;
  await prepareStep(steps[0]!, true);
}

async function nextStep(): Promise<void> {
  if (!tourActive.value) return;
  const current = tourSteps.value[tourIndex.value];
  if (current) markModuleVisited(current.moduleId);
  if (tourIndex.value + 1 >= tourSteps.value.length) {
    exitTour(true);
    return;
  }
  tourIndex.value += 1;
  const next = tourSteps.value[tourIndex.value]!;
  await prepareStep(next, true);
}

async function prevStep(): Promise<void> {
  if (!tourActive.value || tourIndex.value <= 0) return;
  tourIndex.value -= 1;
  const prev = tourSteps.value[tourIndex.value]!;
  await prepareStep(prev, true);
}

function exitTour(restoreFocus = true): void {
  if (!tourActive.value) return;
  const current = tourSteps.value[tourIndex.value];
  if (current) markModuleVisited(current.moduleId);
  tourActive.value = false;
  tourDegradedReason.value = "";
  session.value = null;
  if (restoreFocus && returnFocusEl && document.contains(returnFocusEl)) {
    const target = returnFocusEl;
    returnFocusEl = null;
    void nextTick(() => target.focus());
  } else {
    returnFocusEl = null;
  }
}

/** Called when company selection or folder source identity changes; cleanly cancels stale tour anchors. */
function handleWorkspaceContextChange(nextGeneration: number, nextSourceKey: string | null): void {
  if (!tourActive.value || !session.value) return;
  if (session.value.contextGeneration !== nextGeneration || session.value.sourceKey !== nextSourceKey) {
    exitTour(false);
  }
}

function resetGuideStateForTests(): void {
  atlasOpen.value = false;
  atlasModuleId.value = "overview";
  tourActive.value = false;
  tourSteps.value = [];
  tourIndex.value = 0;
  tourDegradedReason.value = "";
  session.value = null;
  returnFocusEl = null;
  prefs.value = loadPrefs();
}

export function useGuideTour() {
  return {
    prefs,
    atlasOpen,
    atlasModuleId,
    tourActive,
    tourMode,
    tourSteps,
    tourIndex,
    currentStep,
    tourDegradedReason,
    session,
    anchorTick,
    bindGuideNavigator,
    openAtlas,
    closeAtlas,
    startCoreTour: () => startTour("core"),
    startModuleTour: (moduleId: GuideModuleId) => startTour("module", moduleId),
    nextStep,
    prevStep,
    exitTour,
    markModuleVisited,
    handleWorkspaceContextChange,
    resetGuideStateForTests,
  };
}
