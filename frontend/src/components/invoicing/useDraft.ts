import { inject, onBeforeUnmount, reactive, type InjectionKey } from "vue";
import { useModulesStore } from "../../stores/modules";
import { ApiError } from "../../api/client";
import { drafts, type Actual, type Command, type Detail, type Patch, type Profile, type Status, type Summary } from "../../api/invoicingDrafts";
import { toast } from "../../toast";

// Keep only unresolved operations in this workspace session. A rapid A → B → A
// switch must wait for the first write before the new component reads company A.
interface Pending { key:string; done:Promise<void>; patch?:Patch; creating:boolean }
const sessions = new WeakMap<object,Map<string,Pending>>();

export function createDraft(id:string, onAfterWrite?:()=>Promise<void>|void) {
  const api = drafts(id);
  const workspace = useModulesStore();
  if (!sessions.has(workspace)) sessions.set(workspace,new Map());
  const pending = sessions.get(workspace)!;
  let alive = true;
  onBeforeUnmount(() => { alive = false; });
  const state = reactive({
    patch:null as Patch|null, busy:false, error:"", remote:false, locked:"", checked:false, filter:"" as Status|"",
    profile:null as Profile|null, plans:[] as Summary[], detail:null as Detail|null,
    verified:null as Actual|null, generation:0,
  });
  function fail(e:unknown) {
    if (e instanceof ApiError && (e.code === "read_only_remote_unsupported" || /服务器绑定/.test(e.message))) state.remote = true;
    state.error = e instanceof Error ? e.message : "请求失败";
  }
  async function run(job:()=>Promise<void>) {
    if (!alive || state.busy || state.remote) return;
    state.busy = true;
    state.error = "";
    try { await job(); } catch(e) { fail(e); }
    finally { state.busy = false; }
  }
  async function list() {
    if (!alive) return;
    state.plans = [];
    state.plans = await api.list(state.filter, !state.locked);
  }
  async function loadProfile() {
    try { state.profile = await api.profile(); }
    catch(e) {
      if (e instanceof ApiError && e.status === 409) state.remote = true;
      throw e;
    }
  }
  function reset(detail:Detail|null = null) {
    state.detail = detail;
    state.verified = null;
    state.generation++;
  }
  async function recover() {
    state.checked = false;
    const entry = pending.get(id);
    if (!entry) return;
    state.patch = entry.patch ?? null;
    if (state.locked === "profile") await loadProfile();
    else {
      state.filter = "";
      await list();
      try { reset(await api.read(state.locked)); }
      catch(e) {
        if (!(e instanceof ApiError && e.status === 404 && entry.creating && !state.plans.some(p=>p.plan_hash===state.locked))) throw e;
        reset();
      }
    }
    state.checked = true;
  }
  function acknowledge() {
    if (!state.checked || state.busy) return;
    pending.delete(id);
    state.locked = "";
    state.patch = null;
    state.checked = false;
    state.error = "";
  }
  async function start(refresh:()=>Promise<void>) {
    const previous = pending.get(id);
    if (previous) await previous.done;
    if (!alive) return;
    const entry = pending.get(id);
    if (!entry) return refresh();
    state.locked = entry.key;
    await recover();
  }
  // Only definite validation failures leave the form editable. Even a successful
  // read-back needs human acknowledgement before another action becomes available.
  async function write(key:string, job:()=>Promise<void>, patch?:Patch) {
    if (state.locked) return;
    await run(async()=>{
      const done = job();
      pending.set(id,{key,patch,creating:!state.detail,done:done.catch(()=>{})});
      try {
        await done;
        pending.delete(id);
      }
      catch(e) {
        fail(e);
        if (e instanceof ApiError && [400,403,404,415,422].includes(e.status)) {
          pending.delete(id);
          return;
        }
        state.locked = key;
        reset();
        if (alive) await recover();
        return;
      }
      if (!alive) return;
      toast(key === "profile" ? "核准档案已保存" : "已读取最新计划状态");
      state.filter = "";
      await list();
      if (alive && onAfterWrite) await onAfterWrite();
    });
  }
  function save(patch:Patch, hash:string) {
    return write("profile",async()=>{
      state.profile = await api.save(patch,hash);
      reset();
    },patch);
  }
  function advance(hash:string, cmd:Command) {
    return write(hash,async()=>{
      const result = await api.advance(hash,cmd);
      reset(result);
      // The server only persists a verification digest. Never fabricate actual
      // read-back fields from a plan after a reload.
      if (cmd.action === "verify" && result.status === "verified") state.verified = cmd.actual;
    });
  }
  return {api,state,run,start,acknowledge,list,loadProfile,recover,save,advance,reset};
}
export const draftKey:InjectionKey<ReturnType<typeof createDraft>> = Symbol("company draft");
export const useDraft = () => inject(draftKey)!;
