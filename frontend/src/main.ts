import { createApp } from "vue";
import { createPinia } from "pinia";
import App from "./App.vue";
import { createAppRouter } from "./router";
import "./styles.css";
import "./prototype.css";
import "./guides/guide.css";
import { vTooltip } from "./tooltip";
import { applyTypographyPreferences, loadTypographyPreferences } from "./typography";

// Apply persisted body font family and size before mount to prevent font-shift FOUC.
applyTypographyPreferences(loadTypographyPreferences());

// Workspace shell is strictly a top-level surface. If an embedded iframe ever navigates
// to /workspace/*, hand the route back to the top window and refuse to mount a second shell.
function mountWorkspace(): void {
  if (typeof window !== "undefined" && window.self !== window.top) {
    try {
      const topWin = window.top;
      if (topWin && topWin.location.origin === window.location.origin) {
        const sub = window.location.pathname.replace(/^\/workspace(?=\/|$)/, "") || "/";
        const target = `${sub}${window.location.search}${window.location.hash}`;
        if (topWin.location.pathname === "/workspace" || topWin.location.pathname.startsWith("/workspace/")) {
          topWin.dispatchEvent(new CustomEvent("workspace:navigate", { detail: { path: target, refresh: false } }));
          return;
        }
        topWin.location.replace(window.location.href);
        return;
      }
    } catch {
      // Cross-origin framing is never an authorized workspace host; refuse to mount.
    }
    return;
  }
  createApp(App).use(createPinia()).use(createAppRouter()).directive("tooltip", vTooltip).mount("#app");
}

mountWorkspace();
