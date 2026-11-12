import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

const Announcement = createContext<(text: string) => void>(() => {});

/** Keep the run announcer mounted before route data arrives and outside main's focus target. */
export function RunAnnouncementProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState("");
  return <Announcement.Provider value={setMessage}>
    <div className="visually-hidden" data-run-announcement role="status" aria-live="polite" aria-atomic="true">{message}</div>
    {children}
  </Announcement.Provider>;
}

export function useRunAnnouncement(message: string) {
  const announce = useContext(Announcement);
  useEffect(() => {
    // A separate DOM update lets assistive technology subscribe before the first message.
    // Cleanup cancels stale route messages and StrictMode's discarded effect.
    const timer = window.setTimeout(() => announce(message), 150);
    return () => { window.clearTimeout(timer); announce(""); };
  }, [announce, message]);
}
