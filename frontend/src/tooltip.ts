import type { Directive, DirectiveBinding } from "vue";

export const TOOLTIP_DELAY_MS = 300;

export type TooltipValue = string | { text?: string; disabled?: boolean } | null | undefined;

interface TooltipRecord {
  text: string;
  timer?: ReturnType<typeof setTimeout>;
  onEnter: () => void;
  onLeave: () => void;
}

const records = new WeakMap<HTMLElement, TooltipRecord>();
let tooltipEl: HTMLDivElement | null = null;
let activeOwner: HTMLElement | null = null;
let globalsBound = false;

function normalizeText(value: TooltipValue): string {
  if (typeof value === "string") return value.trim();
  if (value && typeof value === "object" && !value.disabled && typeof value.text === "string") {
    return value.text.trim();
  }
  return "";
}

function ensureTooltipEl(): HTMLDivElement | null {
  if (typeof document === "undefined" || !document.body) return null;
  if (!tooltipEl || !tooltipEl.isConnected) {
    tooltipEl = document.createElement("div");
    tooltipEl.className = "ws-tooltip";
    tooltipEl.setAttribute("role", "tooltip");
    tooltipEl.style.display = "none";
    document.body.appendChild(tooltipEl);
  }
  return tooltipEl;
}

export function hideActiveTooltip(): void {
  if (activeOwner) {
    const rec = records.get(activeOwner);
    if (rec?.timer !== undefined) {
      clearTimeout(rec.timer);
      rec.timer = undefined;
    }
    activeOwner = null;
  }
  if (tooltipEl) {
    tooltipEl.style.display = "none";
    tooltipEl.textContent = "";
    tooltipEl.removeAttribute("data-placement");
  }
}

function onGlobalKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape") hideActiveTooltip();
}

function bindGlobals(): void {
  if (globalsBound || typeof window === "undefined") return;
  globalsBound = true;
  window.addEventListener("blur", hideActiveTooltip);
  window.addEventListener("scroll", hideActiveTooltip, true);
  window.addEventListener("keydown", onGlobalKeydown, true);
}

function showTooltipFor(el: HTMLElement, text: string): void {
  if (!el.isConnected || !text) return;
  const node = ensureTooltipEl();
  if (!node) return;
  activeOwner = el;
  node.textContent = text;
  node.style.visibility = "hidden";
  node.style.display = "block";
  node.style.left = "0px";
  node.style.top = "0px";

  const anchor = el.getBoundingClientRect();
  const box = node.getBoundingClientRect();
  const tipW = box.width > 0 ? box.width : 160;
  const tipH = box.height > 0 ? box.height : 28;
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 800;

  let placement: "top" | "bottom" | "right" = "top";
  let left: number;
  let top: number;

  // Vertical left-edge .rail buttons (desktop >640px) open tooltips to the right of the rail
  // so floating descriptions never cover the adjacent rail icon above or below.
  const rail = el.closest(".rail");
  if (rail && vw > 640) {
    const railRight = rail.getBoundingClientRect().right;
    const baseRight = Math.max(anchor.right, railRight);
    placement = "right";
    left = Math.max(8, Math.min(baseRight + 10, vw - tipW - 8));
    top = Math.max(8, Math.min(anchor.top + anchor.height / 2 - tipH / 2, vh - tipH - 8));
  } else {
    top = anchor.top - tipH - 8;
    if (top < 8) {
      const bottomTop = anchor.bottom + 8;
      if (bottomTop + tipH <= vh - 8 || anchor.top < vh / 2) {
        top = bottomTop;
        placement = "bottom";
      }
    }
    top = Math.max(8, Math.min(top, vh - tipH - 8));
    const centeredLeft = anchor.left + anchor.width / 2 - tipW / 2;
    left = Math.max(8, Math.min(centeredLeft, vw - tipW - 8));
  }

  node.setAttribute("data-placement", placement);
  node.style.left = `${Math.round(left)}px`;
  node.style.top = `${Math.round(top)}px`;
  node.style.visibility = "visible";
}

function cancelAndHide(el: HTMLElement): void {
  const rec = records.get(el);
  if (rec?.timer !== undefined) {
    clearTimeout(rec.timer);
    rec.timer = undefined;
  }
  if (activeOwner === el) {
    hideActiveTooltip();
  }
}

function syncTooltipAttrs(el: HTMLElement, text: string): void {
  if (text) {
    el.setAttribute("data-tooltip", text);
    if (el.hasAttribute("title")) el.removeAttribute("title");
  } else {
    el.removeAttribute("data-tooltip");
  }
}

export const vTooltip: Directive<HTMLElement, TooltipValue> = {
  mounted(el: HTMLElement, binding: DirectiveBinding<TooltipValue>) {
    bindGlobals();
    const initial = normalizeText(binding.value);
    syncTooltipAttrs(el, initial);
    const rec: TooltipRecord = {
      text: initial,
      onEnter: () => {
        if (rec.timer !== undefined) {
          clearTimeout(rec.timer);
          rec.timer = undefined;
        }
        if (!rec.text) return;
        rec.timer = setTimeout(() => {
          rec.timer = undefined;
          showTooltipFor(el, rec.text);
        }, TOOLTIP_DELAY_MS);
      },
      onLeave: () => {
        cancelAndHide(el);
      },
    };
    records.set(el, rec);
    el.addEventListener("mouseenter", rec.onEnter);
    el.addEventListener("focusin", rec.onEnter);
    el.addEventListener("mouseleave", rec.onLeave);
    el.addEventListener("focusout", rec.onLeave);
    el.addEventListener("pointerdown", rec.onLeave);
    el.addEventListener("click", rec.onLeave);
  },

  updated(el: HTMLElement, binding: DirectiveBinding<TooltipValue>) {
    const rec = records.get(el);
    if (!rec) return;
    const next = normalizeText(binding.value);
    rec.text = next;
    syncTooltipAttrs(el, next);
    if (!next) {
      cancelAndHide(el);
    } else if (activeOwner === el && tooltipEl) {
      tooltipEl.textContent = next;
    }
  },

  beforeUnmount(el: HTMLElement) {
    const rec = records.get(el);
    if (!rec) return;
    cancelAndHide(el);
    el.removeEventListener("mouseenter", rec.onEnter);
    el.removeEventListener("focusin", rec.onEnter);
    el.removeEventListener("mouseleave", rec.onLeave);
    el.removeEventListener("focusout", rec.onLeave);
    el.removeEventListener("pointerdown", rec.onLeave);
    el.removeEventListener("click", rec.onLeave);
    records.delete(el);
  },
};
