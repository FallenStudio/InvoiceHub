// Shared reference-counted scroll lock so overlapping modals and preview drawers
// never release `html.ws-modal-open` prematurely while another overlay stays open.
let activeLocks = 0;

export function acquireModalScrollLock(): () => void {
  activeLocks += 1;
  if (typeof document !== "undefined") {
    document.documentElement.classList.toggle("ws-modal-open", activeLocks > 0);
  }
  let released = false;
  return () => {
    if (released) return;
    released = true;
    activeLocks = Math.max(0, activeLocks - 1);
    if (typeof document !== "undefined") {
      document.documentElement.classList.toggle("ws-modal-open", activeLocks > 0);
    }
  };
}
