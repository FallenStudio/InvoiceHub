import { createRouter, createWebHistory, type RouteLocation, type RouterHistory } from "vue-router";
import HomeView from "./views/HomeView.vue";
import TemporaryRecognitionView from "./views/TemporaryRecognitionView.vue";
import ClassicModuleView from "./components/ClassicModuleView.vue";
import { skinBypassRequested } from "./appearance";
import { MODULES, PILLARS } from "./modules";

// Served by FastAPI at /workspace/*; deep links fall back to the same index.html.
export const WORKSPACE_BASE = "/workspace/";
// Recovery must survive legacy and unknown deep links; dropping its query would
// let a broken saved skin load again on the next classic-page navigation.
const home = (to: RouteLocation) => ({ path: "/", query: to.query });

export const routes = [
  { path: "/", name: "home", component: HomeView, meta: { title: "首页" } },
  ...PILLARS.filter(item => item.id !== "home" && item.id !== "bookkeeping")
    .map(item => ({ path: item.path, name: item.id, component: HomeView, meta: { title: item.label } })),
  // Independent full-width monthly review routes (M3): matrix and per-cell focus detail.
  { path: "/review/monthly", name: "review-monthly", component: HomeView, meta: { title: "月度资料核对" } },
  { path: "/review/monthly/:month/:kind", name: "review-monthly-detail", component: HomeView, meta: { title: "月度资料核对明细" } },
  { path: "/temporary", name: "temporary", component: TemporaryRecognitionView, meta: { title: "临时识别" } },
  { path: "/tax-kb", name: "tax-kb", component: ClassicModuleView, meta: { title: "税务公开知识库" } },
  ...MODULES.map((item) => ({ path: item.path, name: item.id, component: ClassicModuleView, meta: { title: item.label } })),
  // Earlier module paths now live in the home sidebar and tabs.
  { path: "/companies", redirect: home },
  { path: "/directory", redirect: home },
  { path: "/:rest(.*)*", redirect: home },
];

export function createAppRouter(history: RouterHistory = createWebHistory(WORKSPACE_BASE)) {
  const router = createRouter({ history, routes });
  router.beforeEach((to, from) => {
    if (skinBypassRequested(from.query.no_skin) && to.query.no_skin === undefined) {
      return { path: to.path, hash: to.hash, query: { ...to.query, no_skin: "1" } };
    }
  });
  return router;
}
