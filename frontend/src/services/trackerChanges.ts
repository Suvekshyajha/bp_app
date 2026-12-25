// Tells every open page of this browser, in this tab and in others, that something in the Tracker may have changed.
// Only the fact is sent, never what changed: whoever listens reads it from the server again.

const listeners = new Set<() => void>();
let channel: BroadcastChannel | null = null;

const tell = () => listeners.forEach((listener) => listener());

function open(): BroadcastChannel | null {
  if (!channel && typeof BroadcastChannel === "function") {
    channel = new BroadcastChannel("infomate.tracker");
    channel.onmessage = tell;
  }

  return channel;
}

export function trackerChanged(): void {
  tell();
  open()?.postMessage("changed"); // reaches the other tabs only
}

// Returns the way to stop listening
export function onTrackerChange(listener: () => void): () => void {
  open();
  listeners.add(listener);

  return () => void listeners.delete(listener);
}
