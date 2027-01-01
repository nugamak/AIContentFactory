// Same-origin hint only. No state or document is copied between tabs.
function channel(accountId: string, jobId: string) {
  try {
    return new BroadcastChannel("kadrdeck:cancel:" + JSON.stringify([accountId, jobId]));
  } catch {
    // Storage restrictions or older browsers. Visibility and ordinary polling still work.
    return null;
  }
}

export function notifyJobCancelled(accountId: string | null, jobId: string) {
  if (!accountId) return;
  const sender = channel(accountId, jobId);
  if (!sender) return;
  try {
    sender.postMessage(null);
  } finally {
    sender.close();
  }
}

export function watchJobUpdates(accountId: string, jobId: string, refresh: () => void) {
  let receiver: BroadcastChannel | null = null;
  const visible = () => document.visibilityState === "visible";
  const listen = () => {
    receiver = channel(accountId, jobId);
    if (receiver) receiver.onmessage = () => { if (visible()) refresh(); };
  };
  const visibility = () => {
    receiver?.close();
    receiver = null;
    if (visible()) {
      listen();
      refresh();
    }
  };
  if (visible()) listen();
  document.addEventListener("visibilitychange", visibility);
  return () => {
    document.removeEventListener("visibilitychange", visibility);
    receiver?.close();
  };
}
