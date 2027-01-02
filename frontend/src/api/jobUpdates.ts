// A same-origin message is only a wake-up. Never accept a job state from a peer.
type EventKind = "cancel" | "launch";
const senderId = Math.random().toString(36);

function channel(kind: EventKind, accountId: string, id: string) {
  try {
    return new BroadcastChannel("kadrdeck:" + kind + ":" + JSON.stringify([accountId, id]));
  } catch {
    // Visibility checks and normal polling still work if storage is restricted.
    return null;
  }
}

function notify(kind: EventKind, accountId: string, id: string) {
  const sender = channel(kind, accountId, id);
  if (!sender) return;
  try {
    sender.postMessage(senderId);
  } finally {
    sender.close();
  }
}

export function notifyJobCancelled(accountId: string | null, jobId: string) {
  if (accountId) notify("cancel", accountId, jobId);
}

export function notifyLaunch(accountId: string, doc: string) {
  notify("launch", accountId, doc);
}

function listen(kind: EventKind, accountId: string, id: string, refresh: () => void) {
  const receiver = channel(kind, accountId, id);
  if (receiver) receiver.onmessage = event => {
    if (event.data !== senderId && document.visibilityState === "visible") refresh();
  };
  return () => receiver?.close();
}

// The queue already refreshes its visible list on return. Do not start a
// separate focus request per job.
export function listenForCancellation(accountId: string, jobId: string, refresh: () => void) {
  return listen("cancel", accountId, jobId, refresh);
}

export function watchJobUpdates(accountId: string, id: string, refresh: () => void, kind: EventKind = "cancel") {
  let stop: (() => void) | undefined;
  const visibility = () => {
    stop?.();
    if (document.visibilityState === "visible") {
      stop = listen(kind, accountId, id, refresh);
      refresh();
    }
  };
  if (document.visibilityState === "visible") stop = listen(kind, accountId, id, refresh);
  document.addEventListener("visibilitychange", visibility);
  return () => {
    document.removeEventListener("visibilitychange", visibility);
    stop?.();
  };
}
