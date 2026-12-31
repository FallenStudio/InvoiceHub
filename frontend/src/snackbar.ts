import { ref } from "vue";
import { errorText } from "./format";
import { toast } from "./toast";

export interface SnackbarMessage {
  id: number;
  text: string;
  undoLabel: string;
  busy: boolean;
  canUndo: boolean;
}

export const snackbarState = ref<SnackbarMessage | null>(null);

let seq = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
let remainingMs = 7000;
let startedAt = 0;
let currentUndo: (() => Promise<void> | void) | undefined;

function clearTimer(): void {
  if (timer !== undefined) {
    clearTimeout(timer);
    timer = undefined;
  }
}

export function dismissSnackbar(): void {
  clearTimer();
  snackbarState.value = null;
  currentUndo = undefined;
}

function scheduleClose(ms: number): void {
  clearTimer();
  remainingMs = ms;
  startedAt = Date.now();
  const targetId = snackbarState.value?.id;
  timer = setTimeout(() => {
    const active = snackbarState.value;
    if (active && active.id === targetId && !active.busy) {
      dismissSnackbar();
    }
  }, ms);
}

export function showUndoSnackbar(
  text: string,
  onUndo?: () => Promise<void> | void,
  options: { undoLabel?: string; durationMs?: number } = {},
): void {
  const id = ++seq;
  const durationMs = options.durationMs ?? 7000;
  currentUndo = onUndo;
  snackbarState.value = {
    id,
    text,
    undoLabel: options.undoLabel ?? "撤销",
    busy: false,
    canUndo: typeof onUndo === "function",
  };
  scheduleClose(durationMs);
}

export function pauseSnackbarTimer(): void {
  if (!snackbarState.value || snackbarState.value.busy || timer === undefined) return;
  const elapsed = Date.now() - startedAt;
  remainingMs = Math.max(800, remainingMs - elapsed);
  clearTimer();
}

export function resumeSnackbarTimer(): void {
  if (!snackbarState.value || snackbarState.value.busy || timer !== undefined) return;
  scheduleClose(remainingMs);
}

export async function triggerSnackbarUndo(): Promise<void> {
  const current = snackbarState.value;
  const fn = currentUndo;
  if (!current || !fn || current.busy) return;
  clearTimer();
  current.busy = true;
  try {
    await fn();
    if (snackbarState.value?.id === current.id) {
      dismissSnackbar();
    }
    toast("已撤销");
  } catch (cause) {
    if (snackbarState.value?.id === current.id) {
      dismissSnackbar();
    }
    toast(errorText(cause), "error", 4000);
  }
}
