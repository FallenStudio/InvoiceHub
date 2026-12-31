// Persistent bottom horizontal scrollbar geometry & docking helpers for the Vue workspace.
// Downstream consumer: StickyHorizontalScrollbars.vue (mounted once in App.vue).
// Invariant: never mutates table DOM or steals vertical wheel events; shows a docked bar only
// while a horizontally overflowing table's real bottom sits below the visible scroll boundary,
// and hides automatically once the user reaches the bottom of the list.

export const WORKSPACE_HSCROLL_SELECTOR = [
  ".directory-invoices-wrap",
  ".overview-table-wrap",
  ".payroll__scroll",
  ".temporary-table-scroll",
  ".ws-gsearch__table-wrap",
  ".compare-sources__col .grid",
  "table.ledger",
  "table.grid",
].join(", ");

export const BAR_HEIGHT = 22;
export const MIN_VISIBLE_TABLE_ABOVE_BAR = 40;
export const MIN_BAR_WIDTH = 80;
export const MIN_OVERFLOW_PX = 2;
export const BOTTOM_HANDOFF_EPSILON = 2;
export const OBSTACLE_GAP = 6;
export const DRAWER_GAP = 8;
export const MIN_THUMB_WIDTH = 36;

export interface RectLike {
  left: number;
  top: number;
  right: number;
  bottom: number;
  width: number;
  height: number;
}

export interface DockedScrollbar {
  id: string;
  target: HTMLElement;
  left: number;
  top: number;
  width: number;
  scrollLeft: number;
  scrollWidth: number;
  clientWidth: number;
  maxScroll: number;
  inModal: boolean;
  label: string;
}

export interface ThumbMetrics {
  thumbWidth: number;
  thumbLeft: number;
  travel: number;
  percent: number;
}

const targetIds = new WeakMap<HTMLElement, string>();
let nextTargetId = 1;

export function idForTarget(el: HTMLElement): string {
  let id = targetIds.get(el);
  if (!id) {
    id = `hscroll-${nextTargetId++}`;
    targetIds.set(el, id);
  }
  return id;
}

export function clamp(value: number, min: number, max: number): number {
  if (max <= min) return min;
  return Math.min(max, Math.max(min, value));
}

export function computeThumbMetrics(
  trackWidth: number,
  clientWidth: number,
  scrollWidth: number,
  scrollLeft: number,
): ThumbMetrics {
  const safeTrack = Math.max(0, trackWidth);
  const maxScroll = Math.max(0, scrollWidth - clientWidth);
  if (safeTrack <= 0 || scrollWidth <= 0 || maxScroll <= 0) {
    return { thumbWidth: safeTrack, thumbLeft: 0, travel: 0, percent: 0 };
  }
  const ratio = clamp(clientWidth / scrollWidth, 0.05, 1);
  const thumbWidth = Math.min(safeTrack, Math.max(MIN_THUMB_WIDTH, Math.round(safeTrack * ratio)));
  const travel = Math.max(0, safeTrack - thumbWidth);
  const progress = clamp(scrollLeft / maxScroll, 0, 1);
  const thumbLeft = Math.round(progress * travel);
  const percent = Math.round(progress * 100);
  return { thumbWidth, thumbLeft, travel, percent };
}

export function scrollLeftFromThumbOffset(
  thumbLeft: number,
  travel: number,
  maxScroll: number,
): number {
  if (travel <= 0 || maxScroll <= 0) return 0;
  return clamp((thumbLeft / travel) * maxScroll, 0, maxScroll);
}

function isRectVisible(rect: RectLike): boolean {
  return rect.width > 0 && rect.height > 0;
}

function isClipOverflow(value: string): boolean {
  return value === "auto" || value === "scroll" || value === "hidden" || value === "clip";
}

export function isHorizontallyScrollable(el: HTMLElement): boolean {
  if (!el.isConnected) return false;
  if (el.closest("[data-sticky-hscroll='off']")) return false;
  const maxScroll = el.scrollWidth - el.clientWidth;
  if (maxScroll < MIN_OVERFLOW_PX) return false;
  const style = window.getComputedStyle(el);
  if (style.display === "none" || style.visibility === "hidden") return false;
  const overflowX = style.overflowX || style.overflow;
  return overflowX === "auto" || overflowX === "scroll";
}

export function findTopmostVisibleModal(root: Document = document): HTMLElement | null {
  const backdrops = root.querySelectorAll<HTMLElement>(".ws-modal-back");
  for (let i = backdrops.length - 1; i >= 0; i -= 1) {
    const backdrop = backdrops[i]!;
    const rect = backdrop.getBoundingClientRect();
    if (!isRectVisible(rect)) continue;
    const style = window.getComputedStyle(backdrop);
    if (style.display === "none" || style.visibility === "hidden") continue;
    return backdrop.querySelector<HTMLElement>(".ws-modal") ?? backdrop;
  }
  return null;
}

export function computeClipRect(el: HTMLElement, win: Window = window): RectLike {
  let left = 0;
  let top = 0;
  let right = win.innerWidth;
  let bottom = win.innerHeight;

  let parent = el.parentElement;
  while (parent && parent !== document.documentElement) {
    const style = win.getComputedStyle(parent);
    const clipsX = isClipOverflow(style.overflowX || style.overflow);
    const clipsY = isClipOverflow(style.overflowY || style.overflow);
    if (clipsX || clipsY) {
      const rect = parent.getBoundingClientRect();
      // clientWidth/clientHeight exclude the ancestor's own scrollbars and borders so
      // the docked bar aligns strictly inside the scrollable viewport.
      const contentLeft = rect.left + parent.clientLeft;
      const contentTop = rect.top + parent.clientTop;
      const contentRight = parent.clientWidth > 0 ? contentLeft + parent.clientWidth : rect.right;
      const contentBottom = parent.clientHeight > 0 ? contentTop + parent.clientHeight : rect.bottom;
      if (clipsX) {
        left = Math.max(left, contentLeft);
        right = Math.min(right, contentRight);
      }
      if (clipsY) {
        top = Math.max(top, contentTop);
        bottom = Math.min(bottom, contentBottom);
      }
    }
    parent = parent.parentElement;
  }

  return {
    left,
    top,
    right,
    bottom,
    width: Math.max(0, right - left),
    height: Math.max(0, bottom - top),
  };
}

function collectVisibleRects(
  scope: ParentNode,
  selector: string,
  activeModal: HTMLElement | null,
): RectLike[] {
  const rects: RectLike[] = [];
  const nodes = scope.querySelectorAll<HTMLElement>(selector);
  for (let i = 0; i < nodes.length; i += 1) {
    const node = nodes[i]!;
    if (activeModal && !activeModal.contains(node)) continue;
    if (!activeModal && node.closest(".ws-modal-back")) continue;
    const rect = node.getBoundingClientRect();
    if (!isRectVisible(rect)) continue;
    const style = window.getComputedStyle(node);
    if (style.display === "none" || style.visibility === "hidden") continue;
    rects.push(rect);
  }
  return rects;
}

function labelForTarget(el: HTMLElement): string {
  const table = el.tagName === "TABLE" ? el : el.querySelector("table");
  const raw = table?.getAttribute("aria-label") || el.getAttribute("aria-label") || "";
  return raw ? `${raw} 横向滚动条` : "列表横向滚动条";
}

function overlapsHorizontally(aLeft: number, aRight: number, bLeft: number, bRight: number): boolean {
  return aRight > bLeft && aLeft < bRight;
}

/**
 * Compute all currently docked persistent horizontal scrollbars for visible wide tables.
 * A table receives a docked bar iff:
 * 1. It overflows horizontally (`scrollWidth - clientWidth >= 2`) with `overflow-x: auto|scroll`.
 * 2. At least `MIN_VISIBLE_TABLE_ABOVE_BAR` of the table is visible above the dock line.
 * 3. Its real bottom edge is still below the dock line (`rect.bottom > effectiveBottom + 2`),
 *    so the bar automatically hides the moment the user scrolls to the bottom of the list.
 */
export function computeDockedScrollbars(
  candidates: readonly HTMLElement[],
  root: Document = document,
  win: Window = window,
): DockedScrollbar[] {
  const activeModal = findTopmostVisibleModal(root);
  const bottomObstacles = collectVisibleRects(
    activeModal ?? root,
    ".selection-bar",
    activeModal,
  );
  // Right-side overlay drawers sit above the docked bar; clip bar width so its thumb stays reachable.
  const rightDrawers = activeModal
    ? []
    : collectVisibleRects(root, ".source-preview, .compare-drawer, .server-panel", null);

  const accepted: DockedScrollbar[] = [];

  for (let i = 0; i < candidates.length; i += 1) {
    const el = candidates[i]!;
    if (activeModal) {
      if (!activeModal.contains(el)) continue;
    } else if (el.closest(".ws-modal-back")) {
      continue;
    }
    if (!isHorizontallyScrollable(el)) continue;

    const rect = el.getBoundingClientRect();
    if (rect.width < MIN_BAR_WIDTH || rect.height < MIN_VISIBLE_TABLE_ABOVE_BAR) continue;

    const clip = computeClipRect(el, win);
    if (clip.width < MIN_BAR_WIDTH || clip.height < BAR_HEIGHT + MIN_VISIBLE_TABLE_ABOVE_BAR) continue;

    let barLeft = Math.max(rect.left, clip.left);
    let barRight = Math.min(rect.right, clip.right);
    let effectiveBottom = clip.bottom;

    // Avoid overlapping right-side drawers (preview / compare / server panel).
    for (let d = 0; d < rightDrawers.length; d += 1) {
      const drawer = rightDrawers[d]!;
      if (drawer.bottom <= clip.top || drawer.top >= clip.bottom) continue;
      if (drawer.left < barRight && drawer.right >= barRight - 4) {
        barRight = Math.min(barRight, drawer.left - DRAWER_GAP);
      }
    }

    const barWidth = Math.round(barRight - barLeft);
    if (barWidth < MIN_BAR_WIDTH) continue;

    // Stack cleanly above sticky selection bars that overlap this table's horizontal span.
    for (let o = 0; o < bottomObstacles.length; o += 1) {
      const obs = bottomObstacles[o]!;
      if (!overlapsHorizontally(barLeft, barRight, obs.left, obs.right)) continue;
      if (obs.bottom <= clip.top || obs.top >= effectiveBottom) continue;
      effectiveBottom = Math.min(effectiveBottom, obs.top - OBSTACLE_GAP);
    }

    // Core handoff condition: hide as soon as the table's real bottom enters view.
    if (rect.bottom <= effectiveBottom + BOTTOM_HANDOFF_EPSILON) continue;

    // Require enough table content above the docked bar so we don't dock on a barely peeking header.
    const top = Math.round(effectiveBottom - BAR_HEIGHT);
    if (rect.top > top - MIN_VISIBLE_TABLE_ABOVE_BAR) continue;
    if (top < clip.top) continue;

    const maxScroll = Math.max(0, el.scrollWidth - el.clientWidth);
    accepted.push({
      id: idForTarget(el),
      target: el,
      left: Math.round(barLeft),
      top,
      width: barWidth,
      scrollLeft: el.scrollLeft,
      scrollWidth: el.scrollWidth,
      clientWidth: el.clientWidth,
      maxScroll,
      inModal: activeModal !== null,
      label: labelForTarget(el),
    });
  }

  // If nested scroll wrappers both qualified at nearly the same vertical slot, keep the innermost one.
  return accepted.filter((item) => !accepted.some((other) => other !== item && item.target.contains(other.target)));
}
