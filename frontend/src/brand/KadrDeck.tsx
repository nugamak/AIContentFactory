import symbol from "./kd.svg";
import wordmark from "./wordmark.svg";
import "./kadrdeck.css";

export function KadrMark() {
  return <img className="kd-mark" alt="KadrDeck" width={500} height={352} src={symbol} />;
}

export function Wordmark() {
  return <img className="kd-type" alt="" width={640} height={112} src={wordmark} />;
}

/** Only the header of the public landing opts into motion. */
export function KadrDeck({ reveal = false }: { reveal?: boolean }) {
  return (
    <span className={reveal ? "kd-lockup kd-reveal" : "kd-lockup"} translate="no">
      <span className="kd-emblem">
        <KadrMark />
        {reveal && <span className="kd-shine" aria-hidden="true" />}
      </span>
      <span className="kd-mask"><Wordmark /></span>
    </span>
  );
}
