import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";
import HomeTaskBoard from "../src/components/HomeTaskBoard.vue";
import {
  DEFAULT_TASK_RATIO,
  HOME_LAYOUT_STORAGE_KEY,
  computeSplitWidths,
  loadHomeLayoutPrefs,
  ratioAfterPhysicalDelta,
  saveHomeLayoutPrefs,
} from "../src/homeLayout";
import {
  type HomeTaskItem,
  type HomeTaskScope,
  computeDeadlineStatus,
  formatCompletedTimestamp,
  formatLocalDate,
  formatTasksAsMarkdown,
  getSnoozePlan,
  isMultiLineMarkdown,
  isoWeekKeyForDate,
  isoWeekRangeForDate,
  parseTaskInlineMarkdown,
  periodKeyForDate,
  shiftAnchorDate,
  taskScopeDate,
  validateScheduleAndDeadline,
} from "../src/homeTasksMarkdown";
import { createAppRouter } from "../src/router";
import { dismissSnackbar, snackbarState, triggerSnackbarUndo } from "../src/snackbar";
import { useCompaniesStore } from "../src/stores/companies";
import { useHomeTasksStore } from "../src/stores/homeTasks";
import { useWorkspaceStore } from "../src/stores/workspace";
import { toastMessage } from "../src/toast";
import HomeView from "../src/views/HomeView.vue";

function makeInMemoryTasksFetch(initial: HomeTaskItem[] = [], fixedNow = new Date(2026, 11, 29, 10, 0, 0)) {
  let seq = 1;
  let undoSeq = 1;
  const rows: HomeTaskItem[] = initial.map((item) => ({ ...item }));
  const undoSnapshots = new Map<string, HomeTaskItem[]>();

  function serializeTask(item: HomeTaskItem): HomeTaskItem {
    const out: HomeTaskItem = { ...item };
    if (!out.scheduled_time) delete out.scheduled_time;
    if (!out.deadline_date) delete out.deadline_date;
    if (!out.deadline_time) delete out.deadline_time;
    return out;
  }

  function summarize(items: HomeTaskItem[]) {
    const completed = items.filter((item) => item.completed).length;
    return { total: items.length, completed, pending: items.length - completed };
  }

  function sortTasks(list: HomeTaskItem[]): HomeTaskItem[] {
    return [...list].sort((a, b) => {
      const aTimed = a.linked_date && a.scheduled_time ? 0 : 1;
      const bTimed = b.linked_date && b.scheduled_time ? 0 : 1;
      if (aTimed !== bTimed) return aTimed - bTimed;
      if (aTimed === 0) {
        const dCmp = (a.linked_date || "").localeCompare(b.linked_date || "");
        if (dCmp !== 0) return dCmp;
        const tCmp = (a.scheduled_time || "").localeCompare(b.scheduled_time || "");
        if (tCmp !== 0) return tCmp;
      }
      if (a.sort_order !== b.sort_order) return a.sort_order - b.sort_order;
      return a.id.localeCompare(b.id);
    });
  }

  function buildListPayload(url: URL) {
    const scope = (url.searchParams.get("scope") || "") as HomeTaskScope | "";
    const periodKey = url.searchParams.get("period_key") || "";
    const anchorDate = url.searchParams.get("date") || formatLocalDate(fixedNow);
    const calMonth = url.searchParams.get("month") || anchorDate.slice(0, 7);
    const deadlineLimit = Number(url.searchParams.get("deadline_limit") || "0");
    const deadlineOffset = Number(url.searchParams.get("deadline_offset") || "0");

    const bucket = sortTasks(
      rows.filter((item) => (!scope || item.scope === scope) && (!periodKey || item.period_key === periodKey)),
    ).map(serializeTask);

    const scopeCounts: Record<HomeTaskScope, { period_key: string; total: number; completed: number; pending: number }> = {
      day: {
        period_key: periodKeyForDate("day", anchorDate),
        ...summarize(rows.filter((r) => r.scope === "day" && r.period_key === periodKeyForDate("day", anchorDate))),
      },
      week: {
        period_key: periodKeyForDate("week", anchorDate),
        ...summarize(rows.filter((r) => r.scope === "week" && r.period_key === periodKeyForDate("week", anchorDate))),
      },
      month: {
        period_key: periodKeyForDate("month", anchorDate),
        ...summarize(rows.filter((r) => r.scope === "month" && r.period_key === periodKeyForDate("month", anchorDate))),
      },
      year: {
        period_key: periodKeyForDate("year", anchorDate),
        ...summarize(rows.filter((r) => r.scope === "year" && r.period_key === periodKeyForDate("year", anchorDate))),
      },
    };

    const calendarDays: Record<
      string,
      {
        total: number;
        pending: number;
        completed: number;
        completed_on_day: number;
        scheduled_pending?: number;
        deadline_pending?: number;
        scopes: HomeTaskScope[];
      }
    > = {};
    const touchDay = (dayKey: string) => {
      calendarDays[dayKey] ??= { total: 0, pending: 0, completed: 0, completed_on_day: 0, scopes: [] };
      return calendarDays[dayKey]!;
    };
    for (const item of rows) {
      if (item.linked_date && item.linked_date.startsWith(`${calMonth}-`)) {
        const entry = touchDay(item.linked_date);
        entry.total += 1;
        if (item.completed) {
          entry.completed += 1;
        } else {
          entry.pending += 1;
          if (item.scheduled_time) entry.scheduled_pending = (entry.scheduled_pending ?? 0) + 1;
        }
        if (!entry.scopes.includes(item.scope)) entry.scopes.push(item.scope);
      }
      if (item.completed && item.completed_date && item.completed_date.startsWith(`${calMonth}-`)) {
        const entry = touchDay(item.completed_date);
        entry.completed_on_day += 1;
        if (!entry.scopes.includes(item.scope)) entry.scopes.push(item.scope);
      }
      if (!item.completed && item.deadline_date && item.deadline_date.startsWith(`${calMonth}-`)) {
        const entry = touchDay(item.deadline_date);
        entry.deadline_pending = (entry.deadline_pending ?? 0) + 1;
        if (!entry.scopes.includes(item.scope)) entry.scopes.push(item.scope);
      }
    }

    const dateActivity = rows
      .filter(
        (item) =>
          item.linked_date === anchorDate ||
          (item.completed && item.completed_date === anchorDate) ||
          (!item.completed && item.deadline_date === anchorDate),
      )
      .map(serializeTask);

    const payload: Record<string, unknown> = {
      ok: true,
      tasks: bucket,
      counts: summarize(bucket),
      scope_counts: scopeCounts,
      calendar_month: calMonth,
      calendar_days: calendarDays,
      date_activity: dateActivity,
    };

    if (deadlineLimit > 0) {
      const todayStr = formatLocalDate(fixedNow);
      const nowHm = `${String(fixedNow.getHours()).padStart(2, "0")}:${String(fixedNow.getMinutes()).padStart(2, "0")}`;
      const openWithDeadline = rows.filter((item) => !item.completed && Boolean(item.deadline_date));
      const isOverdue = (item: HomeTaskItem) =>
        item.deadline_date! < todayStr ||
        (item.deadline_date === todayStr && Boolean(item.deadline_time) && item.deadline_time! < nowHm);
      const overdueAll = openWithDeadline
        .filter(isOverdue)
        .sort((a, b) =>
          `${b.deadline_date} ${b.deadline_time || "23:59"}`.localeCompare(
            `${a.deadline_date} ${a.deadline_time || "23:59"}`,
          ),
        );
      const upcomingAll = openWithDeadline
        .filter((item) => !isOverdue(item))
        .sort((a, b) =>
          `${a.deadline_date} ${a.deadline_time || "23:59"}`.localeCompare(
            `${b.deadline_date} ${b.deadline_time || "23:59"}`,
          ),
        );
      payload.deadline_reminders = {
        as_of: fixedNow.toISOString(),
        overdue: {
          total: overdueAll.length,
          items: overdueAll.slice(deadlineOffset, deadlineOffset + deadlineLimit).map(serializeTask),
        },
        upcoming: {
          total: upcomingAll.length,
          items: upcomingAll.slice(deadlineOffset, deadlineOffset + deadlineLimit).map(serializeTask),
        },
      };
    }

    return payload;
  }

  return vi.fn(async (rawUrl: string, init?: RequestInit) => {
    const url = new URL(String(rawUrl), "http://127.0.0.1");
    const method = (init?.method ?? "GET").toUpperCase();

    if (url.pathname === "/api/v1/workspace/tasks" && method === "GET") {
      return new Response(JSON.stringify(buildListPayload(url)));
    }
    if (url.pathname === "/api/v1/workspace/tasks" && method === "POST") {
      const body = JSON.parse(String(init?.body || "{}"));
      if (typeof body.restore_token === "string") {
        const snap = undoSnapshots.get(body.restore_token);
        if (!snap) {
          return new Response(JSON.stringify({ detail: { code: "HOME_TASK_UNDO_EXPIRED", message: "撤销已过期" } }), {
            status: 410,
          });
        }
        undoSnapshots.delete(body.restore_token);
        for (const item of snap) rows.push({ ...item });
        return new Response(
          JSON.stringify({
            ok: true,
            restored_count: snap.length,
            task: serializeTask(snap[0]!),
            tasks: snap.map(serializeTask),
          }),
          { status: 200 },
        );
      }

      if (typeof body.markdown === "string") {
        const created: HomeTaskItem[] = [];
        for (const rawLine of body.markdown.split(/\r?\n/)) {
          const line = rawLine.trim();
          if (!line || /^#{1,6}\s+/.test(line)) continue;
          const doneMatch = /^[-*+]\s+\[([xX ])\]\s+(.+)$/.exec(line);
          const completed = doneMatch ? doneMatch[1]!.toLowerCase() === "x" : false;
          const content = doneMatch ? doneMatch[2]!.trim() : line.replace(/^([-*+]|\d+\.)\s+/, "").trim();
          if (!content) continue;
          const item: HomeTaskItem = {
            id: `ht_${seq++}`,
            scope: body.scope,
            period_key: body.period_key,
            linked_date: body.scope === "day" ? body.period_key : (body.linked_date ?? null),
            content_md: content,
            note_md: "",
            completed,
            completed_date: completed ? (body.completed_date || formatLocalDate(fixedNow)) : null,
            completed_at: completed ? fixedNow.toISOString() : null,
            source_kind: "manual",
            source_ref: "",
            sort_order: rows.length + 1,
            created_at: fixedNow.toISOString(),
            updated_at: fixedNow.toISOString(),
          };
          rows.push(item);
          created.push(serializeTask(item));
        }
        return new Response(
          JSON.stringify({ ok: true, task: created[0], tasks: created, created_count: created.length, duplicate: false }),
          { status: 201 },
        );
      }

      if (body.source_kind === "tax_calendar" && body.source_ref) {
        const existing = rows.find(
          (item) =>
            item.scope === body.scope &&
            item.period_key === body.period_key &&
            item.source_kind === "tax_calendar" &&
            item.source_ref === body.source_ref,
        );
        if (existing) {
          const out = serializeTask(existing);
          return new Response(
            JSON.stringify({ ok: true, task: out, tasks: [out], created_count: 0, duplicate: true }),
            { status: 200 },
          );
        }
      }

      const rawText = String(body.content_md || "").trim();
      const cbMatch = /^[-*+]\s+\[([xX ])\]\s+(.+)$/.exec(rawText);
      const completed = body.completed ?? (cbMatch ? cbMatch[1]!.toLowerCase() === "x" : false);
      const content = cbMatch ? cbMatch[2]!.trim() : rawText;
      const item: HomeTaskItem = {
        id: `ht_${seq++}`,
        scope: body.scope,
        period_key: body.period_key,
        linked_date: body.scope === "day" ? body.period_key : (body.linked_date ?? null),
        scheduled_time: body.scheduled_time ?? null,
        deadline_date: body.deadline_date ?? null,
        deadline_time: body.deadline_time ?? null,
        content_md: content,
        note_md: body.note_md ?? "",
        completed,
        completed_date: completed ? (body.completed_date || formatLocalDate(fixedNow)) : null,
        completed_at: completed ? fixedNow.toISOString() : null,
        source_kind: body.source_kind ?? "manual",
        source_ref: body.source_ref ?? "",
        sort_order: rows.length + 1,
        created_at: fixedNow.toISOString(),
        updated_at: fixedNow.toISOString(),
      };
      rows.push(item);
      const out = serializeTask(item);
      return new Response(
        JSON.stringify({ ok: true, task: out, tasks: [out], created_count: 1, duplicate: false }),
        { status: 201 },
      );
    }

    if (url.pathname.startsWith("/api/v1/workspace/tasks/") && method === "PATCH") {
      const id = decodeURIComponent(url.pathname.split("/").pop() || "");
      const body = JSON.parse(String(init?.body || "{}"));
      const found = rows.find((item) => item.id === id);
      if (!found) {
        return new Response(JSON.stringify({ detail: { code: "HOME_TASK_NOT_FOUND", message: "未找到" } }), { status: 404 });
      }
      if (body.scope !== undefined) found.scope = body.scope;
      if (body.period_key !== undefined) found.period_key = body.period_key;
      if (body.content_md !== undefined) found.content_md = body.content_md;
      if (body.note_md !== undefined) found.note_md = body.note_md;
      if (body.linked_date !== undefined) {
        found.linked_date = body.linked_date;
        if (!found.linked_date && body.scheduled_time === undefined) found.scheduled_time = null;
      }
      if (body.scheduled_time !== undefined) found.scheduled_time = body.scheduled_time;
      if (body.deadline_date !== undefined) {
        found.deadline_date = body.deadline_date;
        if (!found.deadline_date && body.deadline_time === undefined) found.deadline_time = null;
      }
      if (body.deadline_time !== undefined) found.deadline_time = body.deadline_time;
      if (body.completed !== undefined) {
        const nextDone = Boolean(body.completed);
        found.completed = nextDone;
        found.completed_date = nextDone ? (body.completed_date || formatLocalDate(fixedNow)) : null;
        found.completed_at = nextDone ? (found.completed_at || fixedNow.toISOString()) : null;
      }
      return new Response(JSON.stringify({ ok: true, task: serializeTask(found) }));
    }

    if (url.pathname.startsWith("/api/v1/workspace/tasks/") && method === "DELETE") {
      const id = decodeURIComponent(url.pathname.split("/").pop() || "");
      const idx = rows.findIndex((item) => item.id === id);
      if (idx < 0) {
        return new Response(JSON.stringify({ detail: { code: "HOME_TASK_NOT_FOUND", message: "未找到" } }), { status: 404 });
      }
      const [removed] = rows.splice(idx, 1);
      const resBody: Record<string, unknown> = { ok: true, deleted_id: id, task: serializeTask(removed!) };
      if (url.searchParams.get("with_undo") === "1") {
        const token = `undo_${undoSeq++}`;
        undoSnapshots.set(token, [{ ...removed! }]);
        resBody.undo_token = token;
      }
      return new Response(JSON.stringify(resBody));
    }

    if (url.pathname === "/api/v1/workspace/tasks/clear-completed" && method === "POST") {
      const body = JSON.parse(String(init?.body || "{}"));
      const deleted: HomeTaskItem[] = [];
      for (let i = rows.length - 1; i >= 0; i -= 1) {
        if (rows[i]!.scope === body.scope && rows[i]!.period_key === body.period_key && rows[i]!.completed) {
          deleted.push(...rows.splice(i, 1));
        }
      }
      deleted.reverse();
      const resBody: Record<string, unknown> = {
        ok: true,
        deleted_count: deleted.length,
        deleted_tasks: deleted.map(serializeTask),
      };
      if (url.searchParams.get("with_undo") === "1" && deleted.length) {
        const token = `undo_${undoSeq++}`;
        undoSnapshots.set(token, deleted.map((d) => ({ ...d })));
        resBody.undo_token = token;
      }
      return new Response(JSON.stringify(resBody));
    }

    if (url.pathname === "/api/v1/tax-kb/status") {
      return new Response(
        JSON.stringify({
          ok: true,
          mode: "online",
          settings: { revision: 1, cache_budget_mib: 64, online_enabled: true, default_region_code: "320000" },
          cache: { documents: 0, total_bytes: 0, pinned: 0 },
        }),
      );
    }

    if (url.pathname === "/api/v1/tax-kb/calendar") {
      const month = url.searchParams.get("month") || "2026-12";
      return new Response(
        JSON.stringify({
          month,
          region_code: "320000",
          region_label: "江苏省",
          status: "available",
          mode: "online",
          notice: "",
          source_url: "https://12366.chinatax.gov.cn/bsfw/calendar/main",
          items: [
            {
              calendar_id: "cal-15",
              tax_item: "增值税及附加税费申报",
              start_date: `${month}-01`,
              end_date: `${month}-15`,
              authority_code: "132000000",
              authority_name: "江苏省税务局",
              note: "",
            },
          ],
        }),
      );
    }

    return new Response(JSON.stringify({ ok: true, companies: [] }));
  });
}

afterEach(() => {
  vi.useRealTimers();
  dismissSnackbar();
  toastMessage.value = null;
  localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.innerHTML = "";
});

describe("homeTasksMarkdown pure utilities", () => {
  it("locates the owning period even when only an out-of-period deadline or completion is available", () => {
    const dates = { linked_date: null, deadline_date: "2027-01-11" };
    expect(taskScopeDate({ ...dates, scope: "week", period_key: "2026-W53" }, "2027-01-11")).toBe("2026-12-28");
    expect(taskScopeDate({ ...dates, scope: "week", period_key: "2026-W01" }, "2027-01-11")).toBe("2025-12-29");
    expect(taskScopeDate({ ...dates, scope: "year", period_key: "2026" }, "2027-01-11")).toBe("2026-01-01");
    expect(taskScopeDate({ ...dates, scope: "month", period_key: "2026-12" }, "2026-12-12")).toBe("2026-12-12");
    expect(taskScopeDate({ ...dates, scope: "month", period_key: "2026-12", linked_date: "2026-12-28" }, "2027-01-11")).toBe("2026-12-28");
  });

  it("parses Notion inline Markdown safely without raw HTML injection or unsafe links", () => {
    const nodes = parseTaskInlineMarkdown(
      "核对 **进项明细**、*草稿*、`bank_flow`、~~旧备注~~ 与 [12366](https://12366.chinatax.gov.cn/) 和 [恶意](javascript:alert(1))",
    );
    expect(nodes.some((n) => n.kind === "strong" && n.text === "进项明细")).toBe(true);
    expect(nodes.some((n) => n.kind === "em" && n.text === "草稿")).toBe(true);
    expect(nodes.some((n) => n.kind === "code" && n.text === "bank_flow")).toBe(true);
    expect(nodes.some((n) => n.kind === "del" && n.text === "旧备注")).toBe(true);
    expect(nodes.some((n) => n.kind === "link" && n.href === "https://12366.chinatax.gov.cn/")).toBe(true);
    expect(nodes.some((n) => n.kind === "link" && n.text === "恶意")).toBe(false);
    expect(nodes.some((n) => n.kind === "text" && n.text === "恶意")).toBe(true);
  });

  it("computes Monday-first ISO weeks, period shifts, and Markdown export accurately", () => {
    expect(isoWeekKeyForDate("2026-12-29")).toBe("2026-W53");
    expect(isoWeekRangeForDate("2026-12-29")).toEqual({ start: "2026-12-28", end: "2027-01-03" });
    expect(shiftAnchorDate("month", "2026-01-31", 1)).toBe("2026-02-28");
    expect(isMultiLineMarkdown("- [ ] 第一项\n- [x] 第二项")).toBe(true);
    expect(isMultiLineMarkdown("- [ ] 仅一行")).toBe(false);

    const exported = formatTasksAsMarkdown("2026 年 12 月 29 日", [
      {
        id: "ht_1",
        scope: "day",
        period_key: "2026-12-29",
        linked_date: "2026-12-29",
        content_md: "核对 **示例贸易公司** 进项",
        note_md: "核对 12 月发票清单",
        completed: true,
        completed_date: "2026-12-29",
        completed_at: "2026-12-29T10:00:00+00:00",
        source_kind: "manual",
        source_ref: "",
        sort_order: 1,
        created_at: "2026-12-29T09:00:00+00:00",
        updated_at: "2026-12-29T09:00:00+00:00",
      },
    ]);
    expect(exported).toContain("## 2026 年 12 月 29 日");
    expect(exported).toContain("- [x] 核对 **示例贸易公司** 进项（完成于 2026-12-29）");
    expect(exported).toContain("  > 核对 12 月发票清单");
  });

  it("validates schedule vs deadline, formats local strike-through timestamps, and computes live deadline status & snooze plans", () => {
    expect(validateScheduleAndDeadline("2026-12-30", "09:30", "2026-12-30", "09:30").valid).toBe(true);
    expect(validateScheduleAndDeadline("2026-12-30", "14:00", "2026-12-30", "09:30").valid).toBe(false);
    expect(validateScheduleAndDeadline("2026-12-31", null, "2026-12-30", null).valid).toBe(false);
    expect(validateScheduleAndDeadline(null, "09:30", null, null).valid).toBe(false);
    expect(validateScheduleAndDeadline(null, null, null, "17:00").valid).toBe(false);

    // Exact strike-through time formatting in local timezone.
    const now = new Date(2026, 11, 30, 10, 0, 0);
    const sameDayCompleted = new Date(2026, 11, 30, 9, 45, 26).toISOString();
    const sameDayFmt = formatCompletedTimestamp(sameDayCompleted, "2026-12-30", now);
    expect(sameDayFmt.shortLabel).toBe("09:45 完成");
    expect(sameDayFmt.tooltip).toContain("09:45:26");

    const otherDayCompleted = new Date(2026, 11, 28, 16, 12, 0).toISOString();
    const otherDayFmt = formatCompletedTimestamp(otherDayCompleted, "2026-12-28", now);
    expect(otherDayFmt.shortLabel).toBe("12-28 16:12 完成");

    // Deadline urgency boundaries: exact minute is due-now, next minute is overdue, date-only stays today all day.
    expect(computeDeadlineStatus("2026-12-30", "10:00", now)?.state).toBe("due-now");
    expect(computeDeadlineStatus("2026-12-30", "09:59", now)?.state).toBe("overdue");
    expect(computeDeadlineStatus("2026-12-30", "10:45", now)?.countdown).toContain("余 45 分钟");
    expect(computeDeadlineStatus("2026-12-30", null, now)?.state).toBe("today");
    expect(computeDeadlineStatus("2026-12-29", null, now)?.state).toBe("overdue");

    // Snooze plan blocks shifting past an existing deadline.
    const baseTask: HomeTaskItem = {
      id: "ht_snooze",
      scope: "day",
      period_key: "2026-12-30",
      linked_date: "2026-12-30",
      scheduled_time: "14:00",
      deadline_date: "2026-12-30",
      deadline_time: "18:00",
      content_md: "对账",
      note_md: "",
      completed: false,
      completed_date: null,
      completed_at: null,
      source_kind: "manual",
      source_ref: "",
      sort_order: 1,
      created_at: now.toISOString(),
      updated_at: now.toISOString(),
    };
    expect(getSnoozePlan(baseTask, now).allowed).toBe(false);
    expect(getSnoozePlan({ ...baseTask, deadline_date: "2026-12-31", deadline_time: "18:00" }, now)).toMatchObject({
      allowed: true,
      targetDate: "2026-12-31",
      label: "延至明天",
    });
  });
});

describe("HomeTaskBoard & HomeView calendar linkage", () => {
  it("re-reads both pages once after a deadline minute, then lets a long list collapse", async () => {
    const now = new Date(2026, 11, 29, 10, 0);
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(now);
    const rows: HomeTaskItem[] = Array.from({ length: 52 }, (_, index) => ({
      id: String(index), scope: "day", period_key: "2026-12-29", linked_date: "2026-12-29",
      content_md: "核对 " + index, note_md: "", completed: false, completed_date: null, completed_at: null,
      deadline_date: "2026-12-29", deadline_time: index === 0 ? "10:00" : "11:00",
      source_kind: "manual", source_ref: "", sort_order: index, created_at: now.toISOString(), updated_at: now.toISOString(),
    }));
    const fetch = makeInMemoryTasksFetch(rows, now);
    vi.stubGlobal("fetch", fetch);
    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useHomeTasksStore();
    await store.load();
    const wrapper = mount(HomeTaskBoard, { global: { plugins: [pinia] } });
    await flushPromises();
    expect(wrapper.findAll(".home-deadlines__row")).toHaveLength(3);
    fetch.mockClear();
    store.syncClock();
    expect(fetch).not.toHaveBeenCalled();
    now.setMinutes(1);
    vi.setSystemTime(now);
    store.syncClock();
    store.syncClock();
    await flushPromises();
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(wrapper.get(".home-deadlines__summary").text()).toContain("1 项逾期");
    expect(wrapper.findAll(".home-deadlines__row")).toHaveLength(4);
    await wrapper.get(".home-deadlines__actions button").trigger("click");
    await flushPromises();
    expect(wrapper.get(".home-deadlines__actions").text()).toContain("已显示 51 / 52");
    await wrapper.get(".home-deadlines__actions button").trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".home-deadlines__row")).toHaveLength(4);
    wrapper.unmount();
  });

  it("opens the original month from either deadline entry and removes stale rows on a failed period switch", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 11, 29, 10));
    const fetch = makeInMemoryTasksFetch();
    vi.stubGlobal("fetch", fetch);
    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createAppRouter(createMemoryHistory());
    await router.push("/");
    const companies = useCompaniesStore();
    const profile = {
      root_status: "present" as const, subdirs: [], missing_subdir_count: 0, taxpayer_periods: [],
      current_taxpayer_type: null, current_taxpayer_label: "未设置",
    };
    companies.list = { ok: true, target_id: "", watch_dir: "", monitored_company_id: "a", revision: 1,
      companies: [
        { ...profile, id: "a", name: "监控甲", monitored: true, region_code: "310000", root_dir: "/合成/甲", root_path: "/合成/甲", monitored_subdir_key: "cost_invoice_dir" },
        { ...profile, id: "b", name: "选中乙", monitored: false, region_code: "320000", root_dir: "/合成/乙", root_path: "/合成/乙", monitored_subdir_key: null },
      ] };
    companies.selectCompany("b");
    useWorkspaceStore().seeded = true;
    const wrapper = mount(HomeView, { global: { plugins: [pinia, router] } });
    await flushPromises();
    expect(wrapper.get(".tax-cal-card__shortcuts").text()).toContain("选中乙 税费");
    expect(fetch.mock.calls.some(([url]) => url.includes("region_code=320000"))).toBe(true);
    const store = useHomeTasksStore();
    await store.createTask({ scope: "month", period_key: "2026-12", content_md: "年末核对", linked_date: null, deadline_date: "2027-01-10" });
    store.selectDate("2027-01-10");
    await flushPromises();
    expect(wrapper.get(".tax-cal-agenda__deadline").text()).toBe("当日截止");
    await wrapper.get(".tax-cal-agenda__task-btn").trigger("click");
    await flushPromises();
    expect(store.activePeriodKey).toBe("2026-12");
    expect(wrapper.get(".home-task-row").text()).toContain("年末核对");
    store.focusScopeDate("day", "2027-01-10");
    await flushPromises();
    await wrapper.get(".home-deadlines__text").trigger("click");
    await flushPromises();
    expect(store.activePeriodKey).toBe("2026-12");
    expect(wrapper.get(".home-task-row").text()).toContain("年末核对");
    fetch.mockResolvedValueOnce(new Response("{}", { status: 503 }));
    store.stepPeriod(1);
    expect(store.tasks).toHaveLength(0);
    await flushPromises();
    expect(store.error).toBeTruthy();
    expect(wrapper.find(".home-task-row").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("本周期暂无待办");
    await wrapper.findAll(".tax-cal-card__shortcuts button").find((el) => el.text().includes("选中乙"))!.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.query.workflow).toBe("tax");
    expect(companies.selectedId).toBe("b");
    expect(companies.list?.monitored_company_id).toBe("a");
    wrapper.unmount();
  });

  it("supports Day/Week/Month/Year switching, Markdown rendering, strike-through completion, paste import and undo delete", async () => {
    vi.stubGlobal("fetch", makeInMemoryTasksFetch());
    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useHomeTasksStore();
    store.selectedDate = "2026-12-29";
    store.calendarMonth = "2026-12";
    await store.load();

    const wrapper = mount(HomeTaskBoard, { global: { plugins: [pinia] } });
    await flushPromises();

    // Create a Markdown task in Day scope.
    const input = wrapper.get('input[aria-label="新建 Markdown 待办"]');
    await input.setValue("核对 **本月进项** 与 `回单`");
    await wrapper.get("form.home-task-composer").trigger("submit");
    await flushPromises();

    const row = wrapper.get(".home-task-row");
    expect(row.get("strong").text()).toBe("本月进项");
    expect(row.get("code").text()).toBe("回单");
    expect(row.classes()).not.toContain("is-done");

    // Check off the task -> strikes through in place & records exact strike-through completion clock.
    await row.get('[role="checkbox"]').trigger("click");
    await flushPromises();
    expect(wrapper.get(".home-task-row").classes()).toContain("is-done");
    expect(wrapper.get(".home-task-meta__done").text()).toMatch(/\d{2}:\d{2} 完成/);

    // Switch to Week scope and paste a multi-line Markdown checklist.
    await wrapper.findAll('[role="tab"]').find((tab) => tab.text().startsWith("周"))!.trigger("click");
    await flushPromises();
    expect(store.scope).toBe("week");
    expect(wrapper.get("h1").text()).toContain("第 53 周");

    await input.trigger("paste", {
      clipboardData: {
        getData: () => "# 本周重点\n- [ ] 归档 **银行回单**\n- [x] 校验 `开票清单`",
      },
    });
    await flushPromises();
    expect(wrapper.findAll(".home-task-row")).toHaveLength(2);
    expect(wrapper.findAll(".home-task-row.is-done")).toHaveLength(1);

    // Delete first task and restore original record via Undo token snackbar.
    const originalId = store.tasks[0]!.id;
    await wrapper.findAll(".home-task-act--danger")[0]!.trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".home-task-row")).toHaveLength(1);
    expect(snackbarState.value?.text).toContain("已删除 1 条待办");

    await triggerSnackbarUndo();
    await flushPromises();
    expect(wrapper.findAll(".home-task-row")).toHaveLength(2);
    expect(store.tasks.some((t) => t.id === originalId)).toBe(true);

    // Switch to Month and Year tabs cleanly.
    await wrapper.findAll('[role="tab"]').find((tab) => tab.text().startsWith("月"))!.trigger("click");
    await flushPromises();
    expect(wrapper.get("h1").text()).toContain("2026 年 12 月");
    await wrapper.findAll('[role="tab"]').find((tab) => tab.text().startsWith("年"))!.trigger("click");
    await flushPromises();
    expect(wrapper.get("h1").text()).toContain("2026 年度清单");

    wrapper.unmount();
  });

  it("supports confirming a scheduled time, setting a deadline with cross-scope reminder strip, direct check-off, and snooze-to-tomorrow", async () => {
    const fixedNow = new Date(2026, 11, 29, 10, 0, 0);
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(fixedNow);
    vi.stubGlobal("fetch", makeInMemoryTasksFetch([], fixedNow));
    const pinia = createPinia();
    setActivePinia(pinia);
    const store = useHomeTasksStore();
    store.selectedDate = "2026-12-29";
    store.calendarMonth = "2026-12";
    await store.load();

    const wrapper = mount(HomeTaskBoard, { global: { plugins: [pinia] } });
    await flushPromises();

    // Expand schedule tray, input task content + confirm time + set deadline.
    await wrapper.get(".home-composer-clock").trigger("click");
    await wrapper.get('input[aria-label="新建 Markdown 待办"]').setValue("提交 **月度申报表**");
    await wrapper.get('input[aria-label="确认日程时刻"]').setValue("14:30");
    await wrapper.findAll("button").find((btn) => btn.text().includes("+ 设置截止"))!.trigger("click");
    await wrapper.get('input[aria-label="设置截止日期"]').setValue("2026-12-31");
    await wrapper.get('input[aria-label="设置截止时刻"]').setValue("17:00");
    expect(wrapper.get(".home-task-composer__submit").text()).toBe("定下日程");
    await wrapper.get("form.home-task-composer").trigger("submit");
    await flushPromises();

    // Task row shows leading schedule clock and live deadline countdown.
    expect(wrapper.get(".home-task-time").text()).toBe("14:30");
    expect(wrapper.get(".home-task-meta__deadline").text()).toContain("12-31 17:00");

    // Cross-scope deadline reminder section stays visible even after switching to Year view!
    await wrapper.findAll('[role="tab"]').find((tab) => tab.text().startsWith("年"))!.trigger("click");
    await flushPromises();
    expect(wrapper.find(".home-deadlines").exists()).toBe(true);
    expect(wrapper.get(".home-deadlines").text()).toContain("提交 月度申报表");
    expect(wrapper.get(".home-deadlines__countdown").text()).toContain("余 2 天");

    // Switch back to Day view, snooze schedule to tomorrow (keeps deadline 12-31 & time 14:30).
    await wrapper.findAll('[role="tab"]').find((tab) => tab.text().startsWith("日"))!.trigger("click");
    await flushPromises();
    const snoozeBtn = wrapper.findAll(".home-task-act").find((btn) => btn.text() === "延至明天")!;
    await snoozeBtn.trigger("click");
    await flushPromises();
    expect(toastMessage.value?.text).toContain("12月30日 14:30");

    // Direct check-off from the deadline reminder strip removes it from pending reminders.
    expect(wrapper.find(".home-deadlines").exists()).toBe(true);
    await wrapper.get('.home-deadlines__row [role="checkbox"]').trigger("click");
    await flushPromises();
    expect(wrapper.find(".home-deadlines").exists()).toBe(false);

    // Multi-line official 12366 tax_item strings (with CR/LF) are sanitized cleanly to a single line with deadline_date.
    const converted = await store.addFromTaxDeadline("2026-12-15", "增值税\r\n及附加税费申报\n（一般纳税人）", "cal\t15");
    expect(converted.task.content_md).not.toMatch(/[\r\n]/);
    expect(converted.task.content_md).toContain("增值税 及附加税费申报 （一般纳税人）");
    expect(converted.task.deadline_date).toBe("2026-12-15");
    expect(converted.task.source_ref).not.toMatch(/[\t\r\n]/);

    wrapper.unmount();
  });

  it("links the Home Tax Filing Calendar bidirectionally with HomeTaskBoard and converts deadlines with automatic deadline_date", async () => {
    const curYm = `${new Date().getFullYear()}-${String(new Date().getMonth() + 1).padStart(2, "0")}`;
    vi.stubGlobal("fetch", makeInMemoryTasksFetch());
    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createAppRouter(createMemoryHistory());
    await router.push("/");
    await router.isReady();

    const companies = useCompaniesStore();
    companies.list = { ok: true, target_id: "", watch_dir: "", companies: [], monitored_company_id: null, revision: 1 };
    const workspace = useWorkspaceStore();
    workspace.seeded = true;

    const wrapper = mount(HomeView, { global: { plugins: [pinia, router] } });
    await flushPromises();

    // Click the 15th deadline cell on the calendar -> selects that date and pins details without duplicating deadlines in agenda.
    const dueBtn = wrapper.get(`[aria-label="${curYm}-15，1 项申报截止"]`);
    await dueBtn.trigger("click");
    await flushPromises();
    expect(dueBtn.classes()).toContain("is-selected");
    expect(wrapper.get(".tax-cal-details").text()).toContain("增值税及附加税费申报");
    expect(wrapper.find(".tax-cal-agenda__deadlines").exists()).toBe(false);

    // Convert the official 12366 deadline into a tracked Notion Markdown task with deadline_date populated.
    await wrapper.get(".tax-cal-details button.home-text-action").trigger("click");
    await flushPromises();
    expect(wrapper.get(".home-task-row").text()).toContain("增值税及附加税费申报");
    expect(dueBtn.attributes("aria-label")).toBe(`${curYm}-15，1 项申报截止，1 项待办，1 项截止`);
    expect(dueBtn.find(".tax-cal-dot--pending").exists()).toBe(true);
    expect(dueBtn.find(".tax-cal-dot--deadline").exists()).toBe(true);
    expect(wrapper.find(".home-deadlines").exists()).toBe(true);

    // Repeating conversion is idempotent and does not duplicate the task.
    await wrapper.get(".tax-cal-details button.home-text-action").trigger("click");
    await flushPromises();
    expect(wrapper.findAll(".home-task-row")).toHaveLength(1);
    expect(toastMessage.value?.text).toContain("已在当日待办清单中");

    // Checking off from the calendar agenda updates both calendar done dot & task board strikethrough.
    await wrapper.get('.tax-cal-agenda__tasks [role="checkbox"]').trigger("click");
    await flushPromises();
    expect(wrapper.get(".home-task-row").classes()).toContain("is-done");
    expect(dueBtn.find(".tax-cal-dot--done").exists()).toBe(true);
    expect(wrapper.get(".tax-cal-agenda__tasks").text()).toMatch(/当日|完成于/);

    wrapper.unmount();
  });

  it("computes clamped split track widths and persists layout preferences safely", () => {
    // Narrow container disables split without mutating saved preference.
    expect(computeSplitWidths(680, 0.58).canSplit).toBe(false);
    const wide = computeSplitWidths(1012, 0.58);
    expect(wide.canSplit).toBe(true);
    expect(wide.taskPx + wide.calPx + 12).toBe(1012);
    expect(wide.taskPx).toBe(580);
    expect(wide.calPx).toBe(420);

    // Mirror layout ("calendar-left") inverts physical right-drag direction cleanly.
    const movedRightNormal = ratioAfterPhysicalDelta("tasks-left", 1012, 580, 60);
    const movedRightMirror = ratioAfterPhysicalDelta("calendar-left", 1012, 580, 60);
    expect(movedRightNormal).toBeCloseTo(0.64, 3);
    expect(movedRightMirror).toBeCloseTo(0.52, 3);

    // Persists valid prefs and recovers cleanly from corrupted storage.
    saveHomeLayoutPrefs({ layout: "embedded", taskRatio: 0.62, embeddedExpanded: true });
    expect(loadHomeLayoutPrefs()).toEqual({ layout: "embedded", taskRatio: 0.62, embeddedExpanded: true });
    localStorage.setItem(HOME_LAYOUT_STORAGE_KEY, "{bad json");
    expect(loadHomeLayoutPrefs()).toEqual({ layout: "tasks-left", taskRatio: DEFAULT_TASK_RATIO, embeddedExpanded: false });
  });

  it("switches all 4 home layouts without losing unsaved task drafts, supports splitter keyboard/drag resize, and expands embedded week calendar", async () => {
    vi.stubGlobal("fetch", makeInMemoryTasksFetch());
    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createAppRouter(createMemoryHistory());
    await router.push("/");
    await router.isReady();

    const companies = useCompaniesStore();
    companies.list = { ok: true, target_id: "", watch_dir: "", companies: [], monitored_company_id: null, revision: 1 };
    const workspace = useWorkspaceStore();
    workspace.seeded = true;

    const wrapper = mount(HomeView, { global: { plugins: [pinia, router] }, attachTo: document.body });
    await flushPromises();

    // Simulate desktop workbench width >= 756px so split handle activates.
    const wbEl = wrapper.get(".home-workbench").element as HTMLElement;
    vi.spyOn(wbEl, "getBoundingClientRect").mockReturnValue({
      width: 1012, height: 640, top: 0, left: 0, right: 1012, bottom: 640, x: 0, y: 0, toJSON: () => ({}),
    } as DOMRect);
    window.dispatchEvent(new Event("resize"));
    await flushPromises();

    // Type an unsaved composer draft before switching layouts.
    const composer = wrapper.get('input[aria-label="新建 Markdown 待办"]');
    await composer.setValue("未提交草稿 **保留验证**");

    // Keyboard resize via separator adjusts ratio & Home resets to default 58%.
    const sep = wrapper.get('[role="separator"].home-splitter');
    expect(sep.attributes("aria-valuenow")).toBe("58");
    await sep.trigger("keydown", { key: "ArrowRight" });
    await flushPromises();
    expect(Number(wrapper.get('[role="separator"].home-splitter').attributes("aria-valuenow"))).toBeGreaterThan(58);
    await sep.trigger("keydown", { key: "Home" });
    await flushPromises();
    expect(wrapper.get('[role="separator"].home-splitter').attributes("aria-valuenow")).toBe("58");

    // Switch through all 4 layouts via top-bar menu and confirm unsaved draft survives intact.
    const trigger = wrapper.get(".home-layout-trigger");
    for (const [label, expectedClass] of [
      ["日历在左", "home-workbench--calendar-left"],
      ["上下排列", "home-workbench--stacked"],
      ["周历嵌入", "home-workbench--embedded"],
    ] as const) {
      await trigger.trigger("click");
      await flushPromises();
      await wrapper.findAll('[role="menuitemradio"]').find((item) => item.text().includes(label))!.trigger("click");
      await flushPromises();
      expect(wrapper.get(".home-workbench").classes()).toContain(expectedClass);
      expect((wrapper.get('input[aria-label="新建 Markdown 待办"]').element as HTMLInputElement).value).toBe("未提交草稿 **保留验证**");
    }

    // Embedded layout starts in compact 7-day week strip and expands cleanly to full month grid.
    expect(wrapper.find(".tax-cal-week-strip").exists()).toBe(true);
    expect(wrapper.findAll(".tax-cal-week-cell")).toHaveLength(7);
    expect(wrapper.find(".tax-cal-grid").exists()).toBe(false);

    await wrapper.get(".tax-cal-embed__toggle").trigger("click");
    await flushPromises();
    expect(wrapper.find(".tax-cal-grid").exists()).toBe(true);
    expect(wrapper.get(".tax-cal-embed__toggle").text()).toContain("收起为周历");

    await wrapper.get(".tax-cal-embed__toggle").trigger("click");
    await flushPromises();
    expect(wrapper.find(".tax-cal-week-strip").exists()).toBe(true);

    wrapper.unmount();
  });
});
