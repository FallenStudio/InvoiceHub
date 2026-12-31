import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { request } from "../api/client";
import type { AboutPayload, HealthPayload, SettingsPayload } from "../api/types";

// Read-only system snapshot shared by every module view. A refresh keeps the last
// good snapshot visible and only replaces it on success, so a transient failure
// shows an error banner instead of blanking the page.
export const useSystemStore = defineStore("system", () => {
  const health = ref<HealthPayload | null>(null);
  const settings = ref<SettingsPayload | null>(null);
  const about = ref<AboutPayload | null>(null);
  const updateAvailable = computed(() => about.value?.update?.status === "available");
  const loading = ref(false);
  const error = ref("");
  let generation = 0;

  async function refresh(): Promise<void> {
    const turn = ++generation;
    loading.value = true;
    error.value = "";
    try {
      const [nextHealth, nextSettings, nextAbout] = await Promise.all([
        request<HealthPayload>("/api/v1/health"),
        request<SettingsPayload>("/api/v1/settings"),
        request<AboutPayload>("/api/v1/about").catch(() => null),
      ]);
      if (turn !== generation) return;
      health.value = nextHealth;
      settings.value = nextSettings;
      if (nextAbout) about.value = nextAbout;
    } catch (cause) {
      if (turn === generation) error.value = cause instanceof Error ? cause.message : String(cause);
    } finally {
      if (turn === generation) loading.value = false;
    }
  }

  return { health, settings, about, updateAvailable, loading, error, refresh };
});
