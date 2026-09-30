import { Plug } from "lucide-react";
import type { Connection } from "../api/types";
import { useI18n } from "../i18n";
import type { Tone } from "../lib/format";
import { Badge, PlatformMark } from "./primitives";

const TONE: Record<Connection["state"], Tone> = {
  CONNECTED: "ok",
  NOT_CONNECTED: "neutral",
  AUTH_REQUIRED: "warn",
  DEGRADED: "warn",
  DISABLED: "neutral",
};

export function ConnectionCard({ connection: c }: { connection: Connection }) {
  const { t, f } = useI18n();
  return (
    <article className="conn card" aria-label={c.name}>
      <header className="conn__head">
        <PlatformMark platform={c.id} />
        <div className="grow">
          <div className="conn__name">{c.name}</div>
          <div className="faint conn__kind">{t.connections.platform}</div>
        </div>
        <Badge tone={TONE[c.state]} title={c.state}>
          {t.enums.connState[c.state]}
        </Badge>
      </header>
      <footer className="conn__foot">
        <span className="faint">{c.used_by.length ? f(t.connections.usedBy, { list: c.used_by.join(", ") }) : t.connections.usedByNone}</span>
        {c.phase && (
          <span className="chip">
            <Plug /> {f(t.connections.phase, { n: c.phase })}
          </span>
        )}
      </footer>
    </article>
  );
}
