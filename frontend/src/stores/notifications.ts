import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { request } from "../api/client";
import type { AppIconsPayload, NotificationItem, NotificationsPayload } from "../api/types";
import { toast } from "../toast";

export function formatNotificationBadge(count: number): string {
  if (!Number.isFinite(count) || count <= 0) return "";
  return count > 99 ? "99+" : String(Math.floor(count));
}

export const useNotificationsStore = defineStore("notifications", () => {
  const items = ref<NotificationItem[]>([]);
  const unreadCount = ref(0);
  const loading = ref(false);
  const badgeText = computed(() => formatNotificationBadge(unreadCount.value));

  let baseFaviconHref = "";
  let faviconGeneration = 0;
  let iconRequest = 0;
  const initialIconLink = typeof document !== "undefined" ? document.getElementById("appIconLink") : null;
  const initialIconId = initialIconLink?.getAttribute("data-app-icon")?.trim() || "";
  const initialPreviewUrl = initialIconLink?.getAttribute("data-app-icon-preview")?.trim() || "";
  const selectedIcon = ref(initialIconId);
  const selectedIconPreviewUrl = ref(initialPreviewUrl);

  function setBaseFavicon(href: string): void {
    if (!href || typeof document === "undefined") return;
    ++iconRequest;
    baseFaviconHref = href;
    // Publish the new base even if canvas decoding fails. A zero count also
    // invalidates pending onload callbacks from the previous notification.
    const link = document.createElement("link");
    link.id = "appIconLink";
    link.rel = "icon";
    link.type = "image/png";
    link.href = href;
    if (selectedIcon.value) link.dataset.appIcon = selectedIcon.value;
    if (selectedIconPreviewUrl.value) link.dataset.appIconPreview = selectedIconPreviewUrl.value;
    const old = document.getElementById(link.id);
    if (old) old.replaceWith(link);
    else document.head.appendChild(link);
    drawFaviconWithBadge(unreadCount.value);
  }

  function applyAppIcon(icon: { id?: string; favicon_url?: string; preview_url?: string } | null | undefined): void {
    if (!icon) return;
    const id = String(icon.id || "").trim();
    const preview = String(icon.preview_url || "").trim();
    const favicon = String(icon.favicon_url || "").trim();
    if (id) selectedIcon.value = id;
    if (preview) selectedIconPreviewUrl.value = preview;
    if (favicon) {
      if (baseFaviconHref !== favicon) setBaseFavicon(favicon);
      else if (typeof document !== "undefined") {
        const link = document.getElementById("appIconLink");
        if (link) {
          if (selectedIcon.value) link.dataset.appIcon = selectedIcon.value;
          if (selectedIconPreviewUrl.value) link.dataset.appIconPreview = selectedIconPreviewUrl.value;
        }
      }
    }
  }

  async function refreshAppIcon(): Promise<void> {
    const turn = ++iconRequest;
    try {
      const data = await request<AppIconsPayload>("/api/v1/app-icon");
      const applied = data.icons?.find((item) => item.id === data.icon);
      if (turn !== iconRequest || !applied?.favicon_url) return;
      applyAppIcon(applied);
    } catch {
      // Keep the last confirmed icon until the next event or reconnect.
    }
  }

  function drawFaviconWithBadge(count: number): void {
    if (typeof document === "undefined") return;
    const turn = ++faviconGeneration;
    const link = document.querySelector<HTMLLinkElement>("#appIconLink");
    if (!link) return;
    if (!baseFaviconHref) {
      baseFaviconHref = link.getAttribute("href") || link.href || "";
    }
    const label = formatNotificationBadge(count);
    if (!label) {
      if (baseFaviconHref) link.href = baseFaviconHref;
      return;
    }
    if (typeof HTMLCanvasElement === "undefined" || typeof Image === "undefined") return;
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      if (turn !== faviconGeneration) return;
      try {
        const size = 64;
        const canvas = document.createElement("canvas");
        canvas.width = size;
        canvas.height = size;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;
        ctx.drawImage(img, 0, 0, size, size);
        const radius = label.length >= 3 ? 17 : 15;
        const extraSpan = label.length >= 3 ? 6 : 0;
        const cxRight = size - radius - 1;
        const cxLeft = cxRight - extraSpan * 2;
        const cy = radius + 1;
        ctx.fillStyle = "#ffffff";
        ctx.beginPath();
        ctx.arc(cxLeft, cy, radius + 2, Math.PI * 0.5, Math.PI * 1.5);
        ctx.arc(cxRight, cy, radius + 2, -Math.PI * 0.5, Math.PI * 0.5);
        ctx.closePath();
        ctx.fill();
        ctx.fillStyle = "#e53935";
        ctx.beginPath();
        ctx.arc(cxLeft, cy, radius, Math.PI * 0.5, Math.PI * 1.5);
        ctx.arc(cxRight, cy, radius, -Math.PI * 0.5, Math.PI * 0.5);
        ctx.closePath();
        ctx.fill();
        ctx.fillStyle = "#ffffff";
        ctx.font = `700 ${label.length >= 3 ? 16 : label.length === 2 ? 19 : 21}px sans-serif`;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(label, (cxLeft + cxRight) * 0.5, cy + 1);
        link.href = canvas.toDataURL("image/png");
      } catch {
        // Ignore canvas failures in constrained headless/test DOM environments.
      }
    };
    if (baseFaviconHref) img.src = baseFaviconHref;
  }

  function setUnread(next: number): void {
    const clean = Number.isFinite(next) ? Math.max(0, Math.floor(next)) : 0;
    unreadCount.value = clean;
    drawFaviconWithBadge(clean);
  }

  async function load(): Promise<void> {
    loading.value = true;
    try {
      const data = await request<Partial<NotificationsPayload>>("/api/v1/notifications");
      if (Array.isArray(data?.items)) {
        items.value = data.items;
      }
      if (typeof data?.unread_count === "number") {
        setUnread(data.unread_count);
      }
    } catch {
      // Notification center is non-blocking; transient errors keep last visible state.
    } finally {
      loading.value = false;
    }
  }

  function onNotificationEvent(rawData: string): void {
    try {
      const parsed = JSON.parse(rawData || "{}") as { payload?: Partial<NotificationItem> & { unread_count?: number } };
      const payload = parsed?.payload;
      if (!payload || typeof payload.id !== "number") {
        void load();
        return;
      }
      const nextItem: NotificationItem = {
        id: payload.id,
        category: typeof payload.category === "string" ? payload.category : "info",
        title: typeof payload.title === "string" ? payload.title : "系统通知",
        message: typeof payload.message === "string" ? payload.message : "",
        payload: payload.payload ?? {},
        read: Boolean(payload.read),
        created_at: typeof payload.created_at === "string" ? payload.created_at : "",
      };
      if (!items.value.some((existing) => existing.id === nextItem.id)) {
        items.value = [nextItem, ...items.value].slice(0, 200);
      }
      if (typeof payload.unread_count === "number") {
        setUnread(payload.unread_count);
      } else if (!nextItem.read) {
        setUnread(unreadCount.value + 1);
      }
      const summary = [nextItem.title, nextItem.message].filter(Boolean).join("：");
      if (summary) {
        toast(summary, nextItem.category === "error" ? "error" : "info");
      }
    } catch {
      void load();
    }
  }

  async function markRead(ids?: number[]): Promise<void> {
    try {
      const body = ids?.length ? { ids } : { all: true };
      const res = await request<{ ok?: boolean; unread_count?: number }>("/api/v1/notifications/read", {
        method: "POST",
        body,
      });
      if (ids?.length) {
        const idSet = new Set(ids);
        items.value = items.value.map((item) => (idSet.has(item.id) ? { ...item, read: true } : item));
      } else {
        items.value = items.value.map((item) => ({ ...item, read: true }));
      }
      if (typeof res?.unread_count === "number") {
        setUnread(res.unread_count);
      } else {
        setUnread(items.value.filter((item) => !item.read).length);
      }
    } catch {
      // Ignore transient mark-read failure; next load reconciles.
    }
  }

  async function clearAll(): Promise<void> {
    try {
      await request<{ ok?: boolean; unread_count?: number }>("/api/v1/notifications", {
        method: "DELETE",
      });
      items.value = [];
      setUnread(0);
    } catch {
      // Ignore transient clear failure.
    }
  }

  return {
    items,
    unreadCount,
    loading,
    badgeText,
    load,
    onNotificationEvent,
    markRead,
    clearAll,
    setUnread,
    selectedIcon,
    selectedIconPreviewUrl,
    applyAppIcon,
    setBaseFavicon,
    refreshAppIcon,
  };
});
