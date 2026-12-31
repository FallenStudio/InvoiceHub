import { inject, onBeforeUnmount, reactive, type InjectionKey } from "vue";
import { ApiError } from "../../api/client";
import {
  etaxApi,
  etaxErrorMessage,
  type EtaxPrefilingResult,
  type EtaxSnapshots,
  type EtaxState,
  type EtaxWritebackConfirmResult,
  type EtaxWritebackPreview,
} from "../../api/etaxReadonly";
import { useModulesStore } from "../../stores/modules";
import { toast } from "../../toast";

export type EtaxLockKind = "" | "bind" | "snapshots" | "confirm";

// Keep unresolved write state per company inside this workspace session so rapid
// A -> B -> A company switches wait for in-flight requests and re-enter read-only
// recovery instead of replaying an unknown write.
interface PendingEtaxOp {
  kind: Exclude<EtaxLockKind, "">;
  previewHash?: string;
  done: Promise<void>;
}

const sessions = new WeakMap<object, Map<string, PendingEtaxOp>>();

// Pre-write rejection codes guaranteed by the backend to happen before any disk write.
// They leave forms editable without locking recovery.
const DEFINITE_PREWRITE_CODES = new Set([
  "ETAX_FORBIDDEN",
  "ETAX_INVALID",
  "ETAX_INVALID_BODY",
  "ETAX_JSON_REQUIRED",
  "ETAX_ORIGIN",
  "ETAX_SIZE_LIMIT",
  "ETAX_IDENTITY_SWITCHED",
  "ETAX_SUBJECT_FINGERPRINT_MISMATCH",
  "ETAX_FORM_MISSING",
  "ETAX_RECEIPTS_MISSING",
  "ETAX_NO_CHANGES",
  "ETAX_INCOMPLETE_SOCIAL",
  "ETAX_SOURCE_TOO_LONG",
  "ETAX_ALREADY_APPLIED",
]);

export function createEtaxController(companyId: string) {
  const api = etaxApi(companyId);
  const workspace = useModulesStore();
  if (!sessions.has(workspace)) sessions.set(workspace, new Map());
  const pending = sessions.get(workspace)!;
  let alive = true;
  onBeforeUnmount(() => {
    alive = false;
  });

  const state = reactive({
    busy: false,
    error: "",
    errorCode: "",
    remote: false,
    recoveryRequired: false,
    locked: "" as EtaxLockKind,
    checked: false,
    pendingPreviewHash: "",
    appliedOnReadback: null as boolean | null,
    data: null as EtaxState | null,
    activeFingerprint: "",
    identitySwitched: false,
    prefilingPeriod: "",
    prefilingResult: null as EtaxPrefilingResult | null,
    writebackPreview: null as EtaxWritebackPreview | null,
    lastConfirm: null as EtaxWritebackConfirmResult | null,
    generation: 0,
  });

  function clearDerivedResults() {
    state.prefilingResult = null;
    state.writebackPreview = null;
  }

  function applyLoadedState(next: EtaxState, syncFingerprint = false) {
    state.data = next;
    state.recoveryRequired = false;
    if (syncFingerprint || (!state.activeFingerprint && next.subject_fingerprint)) {
      state.activeFingerprint = next.subject_fingerprint ?? "";
    }
    if (!state.prefilingPeriod && next.snapshots.prefiling_form?.period) {
      state.prefilingPeriod = next.snapshots.prefiling_form.period;
    }
    state.generation++;
  }

  function handleFailure(error: unknown) {
    const code = error instanceof ApiError ? error.code : "";
    state.errorCode = code;
    state.error = etaxErrorMessage(error);
    if (code === "ETAX_SOURCE_UNAVAILABLE") {
      state.remote = true;
    }
    if (code === "ETAX_RECOVERY_REQUIRED") {
      state.recoveryRequired = true;
      clearDerivedResults();
    }
    if (
      code === "ETAX_IDENTITY_SWITCHED" ||
      code === "ETAX_SUBJECT_FINGERPRINT_MISMATCH" ||
      code === "ETAX_ALREADY_APPLIED" ||
      code === "ETAX_CONFLICT"
    ) {
      clearDerivedResults();
    }
  }

  async function run(job: () => Promise<void>) {
    if (!alive || state.busy) return;
    state.busy = true;
    state.error = "";
    state.errorCode = "";
    try {
      await job();
    } catch (error) {
      handleFailure(error);
    } finally {
      state.busy = false;
    }
  }

  async function loadState(syncFingerprint = false) {
    if (!alive) return;
    const next = await api.state();
    if (!alive) return;
    applyLoadedState(next, syncFingerprint);
  }

  async function recover() {
    state.checked = false;
    state.appliedOnReadback = null;
    const entry = pending.get(companyId);
    if (entry) {
      state.locked = entry.kind;
      state.pendingPreviewHash = entry.previewHash ?? "";
    }
    await loadState(false);
    if (!alive) return;
    if (state.locked === "confirm" && state.pendingPreviewHash && state.data) {
      state.appliedOnReadback = state.data.applied_previews.includes(state.pendingPreviewHash);
    }
    state.checked = true;
  }

  function acknowledgeRecovery() {
    if (!state.checked || state.busy || state.recoveryRequired) return;
    pending.delete(companyId);
    state.locked = "";
    state.checked = false;
    state.pendingPreviewHash = "";
    state.appliedOnReadback = null;
    state.error = "";
    state.errorCode = "";
    clearDerivedResults();
    if (state.data) {
      state.activeFingerprint = state.data.subject_fingerprint ?? "";
    }
  }

  async function start() {
    const previous = pending.get(companyId);
    if (previous) await previous.done;
    if (!alive) return;
    const entry = pending.get(companyId);
    if (entry) {
      state.locked = entry.kind;
      state.pendingPreviewHash = entry.previewHash ?? "";
      await recover();
      return;
    }
    await loadState(true);
  }

  // Write guard: definite pre-write rejections leave forms editable; timeouts,
  // 5xx, 409 conflicts, or truncated responses lock all writes and force a
  // read-only GET /state check before the user can continue.
  async function write(
    kind: Exclude<EtaxLockKind, "">,
    job: () => Promise<void>,
    options: { previewHash?: string; successToast: string } = { successToast: "本地状态已更新" },
  ) {
    if (state.locked || state.recoveryRequired || state.remote) return;
    await run(async () => {
      const done = job();
      pending.set(companyId, {
        kind,
        previewHash: options.previewHash,
        done: done.catch(() => {}),
      });
      try {
        await done;
        pending.delete(companyId);
      } catch (error) {
        handleFailure(error);
        const code = error instanceof ApiError ? error.code : "";
        const definitePrewrite =
          error instanceof ApiError &&
          ([400, 403, 413, 415, 422].includes(error.status) || DEFINITE_PREWRITE_CODES.has(code));
        if (definitePrewrite && code !== "ETAX_RECOVERY_REQUIRED") {
          pending.delete(companyId);
          return;
        }
        if (code === "ETAX_RECOVERY_REQUIRED") {
          pending.delete(companyId);
          return;
        }
        state.locked = kind;
        state.pendingPreviewHash = options.previewHash ?? "";
        clearDerivedResults();
        if (alive) {
          try {
            await recover();
          } catch (readError) {
            handleFailure(readError);
          }
        }
        return;
      }
      if (!alive) return;
      toast(options.successToast);
    });
  }

  async function bindSubject(fingerprint: string) {
    const revision = state.data?.revision ?? 0;
    const previousFp = state.data?.subject_fingerprint ?? null;
    await write(
      "bind",
      async () => {
        const updated = await api.bindSubject({
          subject_fingerprint: fingerprint,
          revision,
          confirm: true,
          identity_switched: state.identitySwitched,
        });
        if (!alive) return;
        const applied = state.data?.applied_previews ?? [];
        applyLoadedState({ ...updated, applied_previews: applied }, true);
        clearDerivedResults();
        state.lastConfirm = null;
      },
      {
        successToast: previousFp && previousFp !== fingerprint
          ? "主体指纹已更换，旧暂存快照已清空"
          : "主体指纹已绑定",
      },
    );
  }

  async function stageSnapshots(snapshots: EtaxSnapshots) {
    const revision = state.data?.revision ?? 0;
    const fingerprint = state.activeFingerprint.trim();
    await write(
      "snapshots",
      async () => {
        const updated = await api.stageSnapshots({
          subject_fingerprint: fingerprint,
          revision,
          snapshots,
          identity_switched: state.identitySwitched,
        });
        if (!alive) return;
        const applied = state.data?.applied_previews ?? [];
        applyLoadedState({ ...updated, applied_previews: applied }, false);
        // Any snapshot update invalidates older pre-filing diff and writeback previews.
        clearDerivedResults();
        if (updated.snapshots.prefiling_form?.period) {
          state.prefilingPeriod = updated.snapshots.prefiling_form.period;
        }
      },
      { successToast: "离线只读快照已暂存到本地" },
    );
  }

  async function reconcilePrefiling(period: string) {
    if (state.locked || state.recoveryRequired || state.remote) return;
    await run(async () => {
      state.prefilingResult = null;
      const result = await api.reconcilePrefiling({
        subject_fingerprint: state.activeFingerprint.trim(),
        period,
        identity_switched: state.identitySwitched,
      });
      if (!alive) return;
      state.prefilingPeriod = result.period;
      state.prefilingResult = result;
    });
  }

  async function previewWriteback() {
    if (state.locked || state.recoveryRequired || state.remote) return;
    await run(async () => {
      state.writebackPreview = null;
      state.lastConfirm = null;
      const result = await api.previewWriteback({
        subject_fingerprint: state.activeFingerprint.trim(),
        identity_switched: state.identitySwitched,
      });
      if (!alive) return;
      state.writebackPreview = result;
    });
  }

  async function confirmWriteback(preview: EtaxWritebackPreview) {
    await write(
      "confirm",
      async () => {
        const confirmed = await api.confirmWriteback({
          subject_fingerprint: state.activeFingerprint.trim(),
          preview_hash: preview.preview_hash,
          tax_revision: preview.tax_revision,
          declaration_revision: preview.declaration_revision,
          confirm: true,
          identity_switched: state.identitySwitched,
        });
        if (!alive) return;
        state.lastConfirm = confirmed;
        state.writebackPreview = null;
        await loadState(false);
        // Cached CompanyTax / CompanyPayroll panels may hold pre-writeback values.
        window.dispatchEvent(new CustomEvent("workspace:company-refreshed", { detail: { companyId } }));
      },
      {
        previewHash: preview.preview_hash,
        successToast: "申报回执已确认回写至本地记录",
      },
    );
  }

  return {
    api,
    state,
    run,
    start,
    loadState,
    recover,
    acknowledgeRecovery,
    bindSubject,
    stageSnapshots,
    reconcilePrefiling,
    previewWriteback,
    confirmWriteback,
    clearDerivedResults,
  };
}

export const etaxKey: InjectionKey<ReturnType<typeof createEtaxController>> = Symbol("company etax readonly");
export const useEtax = () => inject(etaxKey)!;
