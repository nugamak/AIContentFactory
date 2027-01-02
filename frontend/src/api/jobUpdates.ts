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
  // A direct link still reading its first response does not know the doc yet.
  notify("launch", accountId, "");
}

function listen(kind: EventKind, accountId: string, id: string, refresh: () => void, includeHidden = false) {
  const receiver = channel(kind, accountId, id);
  if (receiver) receiver.onmessage = event => {
    if (event.data !== senderId && (includeHidden || document.visibilityState === "visible")) refresh();
  };
  return () => receiver?.close();
}

export function listenDuringLaunchRead(accountId: string, mark: () => void, doc = "") {
  return listen("launch", accountId, doc, mark, true);
}

export function listenForCancellation(accountId: string, jobId: string, disarm: () => void, refresh: () => void) {
  // Disarm a hidden confirmation immediately, but wait for visibility before
  // fetching. Rows without a matching hint do not add a focus request.
  const resume = () => {
    if (document.visibilityState !== "visible") return;
    document.removeEventListener("visibilitychange", resume);
    refresh();
  };
  const stop = listen("cancel", accountId, jobId, () => {
    disarm();
    if (document.visibilityState === "visible") resume();
    else document.addEventListener("visibilitychange", resume);
  }, true);
  return () => {
    document.removeEventListener("visibilitychange", resume);
    stop();
  };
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
