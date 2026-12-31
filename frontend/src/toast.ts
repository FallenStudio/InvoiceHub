import { ref } from "vue";

// Top-center floating toast: short, self-dismissing (2s) confirmation for neutral/success
// notifications and feedback. Errors that need action stay as in-page banners.
export const toastMessage = ref<{ text: string; tone: "info" | "error"; id: number } | null>(null);
let timer: ReturnType<typeof setTimeout> | undefined;
let seq = 0;

export function toast(text: string, tone: "info" | "error" = "info", ms = 2000): void {
  clearTimeout(timer);
  toastMessage.value = { text, tone, id: ++seq };
  timer = setTimeout(() => { toastMessage.value = null; }, ms);
}
