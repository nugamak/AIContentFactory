import { KeyRound, Plug } from "lucide-react";
import type { Connection } from "../api/types";
import { type Tone, stateLabel } from "../lib/format";
import { Badge, PlatformMark } from "./primitives";

const TONE: Record<Connection["state"], Tone> = {
  CONNECTED: "ok",
  NOT_CONNECTED: "neutral",
  AUTH_REQUIRED: "warn",
  DEGRADED: "warn",
  DISABLED: "neutral",
};

export function ConnectionCard({ connection }: { connection: Connection }) {
  const c = connection;
  return (
    <article className="conn card" aria-label={c.name}>
      <header className="conn__head">
        {c.kind === "platform" ? (
          <PlatformMark platform={c.id as "YOUTUBE"} />
        ) : (
          <span className="conn__icon" aria-hidden>
            <KeyRound />
          </span>
        )}
        <div className="grow">
          <div className="conn__name">{c.name}</div>
          <div className="faint conn__kind">{c.kind === "platform" ? "Publishing platform" : "AI provider"}</div>
        </div>
        <Badge tone={TONE[c.state]}>{stateLabel(c.state)}</Badge>
      </header>
      <p className="conn__detail">{c.detail}</p>
      <footer className="conn__foot">
        {c.kind === "platform" ? (
          <span className="faint">
            {c.used_by.length ? `Used by ${c.used_by.join(", ")}` : "Not used by any account"}
          </span>
        ) : (
          <span className="faint">
            Key: {c.key_stored === null ? "credential store unavailable" : c.key_stored ? "stored" : "not stored"}
          </span>
        )}
        <span className="chip">
          <Plug /> {c.phase ? `Phase ${c.phase}` : "Planned"}
        </span>
      </footer>
    </article>
  );
}
