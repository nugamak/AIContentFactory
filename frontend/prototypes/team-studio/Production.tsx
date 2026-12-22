import { Robot } from "./Robot";
import { living } from "./livingSlot";
import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  Activity,
  CalendarClock,
  Clapperboard,
  Clock3,
  Layers3,
  Film,
  Orbit as OrbitIcon,
  PanelTop,
  Settings2,
  Sparkles,
  TriangleAlert,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import { useStudio } from "./context";
import { clipUrl, get, jobUrl, pathFor } from "./data";
import { watchReservation } from "./reservation";
import { gpuGuard, knownSpend, latestDuration } from "./compose";

// No inference about draft execution. Queue and Review belong to the selected account.
// Worker, VRAM and billed totals describe the installation.
export function Production() {
  const { a, f, t, en, online, show } = useStudio();
  if (!online) return null;
  const jobs = f.jobs?.filter((j) => j.account_id === a.id);
  const active = jobs?.filter((j) => ["RUNNING", "LEASED"].includes(j.state));
  const errors = jobs?.filter((j) => ["FAILED", "DEAD_LETTER"].includes(j.state));
  const review = f.clips?.filter((c) => c.review_state === "NEW" && c.reviewable && !c.rights.blocked);
  const gpu = f.tel?.gpu;
  const duration = latestDuration({ ...f, jobs });
  const queue = (id?: string) =>
    id ? jobUrl({ id }) + "&account=" + encodeURIComponent(a.slug) : pathFor(a, "/queue");
  function stat(
    Icon: LucideIcon,
    title: string,
    value: string | number | undefined,
    url: string,
    alert = false,
  ) {
    return (
      <a className={alert ? "attention" : ""} href={url} target="_blank" rel="noreferrer">
        <span>
          <Icon />
          {title}
        </span>
        <b>{value ?? "—"}</b>
      </a>
    );
  }
  return (
    <section className="production" aria-label={t("Состояние производства", "Production status")}>
      <div className="accountData">
        <small>
          {a.name} · {t("очередь до 50 задач и Review", "up to 50 jobs and Review")}
        </small>
        {stat(Activity, t("В работе", "Running"), active?.length, queue(active?.[0]?.id))}
        {stat(
          Clapperboard,
          t("На проверке", "To review"),
          review?.length,
          pathFor(a, review?.[0] ? clipUrl(review[0]) : "review"),
          !!review?.length,
        )}
        {stat(TriangleAlert, t("Ошибки", "Errors"), errors?.length, queue(errors?.[0]?.id), !!errors?.length)}
        {stat(
          Clock3,
          t("Время задачи", "Last job time"),
          duration ? duration.seconds + t(" с", " s") : undefined,
          queue(duration?.id),
        )}
      </div>
      <div className="systemData">
        <small>{t("Система · все аккаунты", "System · all accounts")}</small>
        {stat(Layers3, t("Воркеры", "Workers"), f.status?.workers_live, "/workers")}
        <button onClick={() => show("resources")}>
          <span>GPU / VRAM</span>
          <b>
            {gpu?.available
              ? (gpu.utilization_pct == null ? "—" : gpu.utilization_pct + "%") +
                " · " +
                Math.round((gpu.free_mb / 1024) * 10) / 10 +
                t(" ГБ своб.", " GB free")
              : "—"}
          </b>
        </button>
        {stat(Wallet, t("Учтено сегодня", "Known today"), knownSpend(f, en ? "en" : "ru"), "/costs")}
      </div>
    </section>
  );
}

export function Orbit({ children }: { children: ReactNode }) {
  const { f, t, show, ask, modal, a, online } = useStudio();
  const [visible, toggle] = useState(() => {
    try {
      return localStorage.getItem("lab.orbit") !== "off";
    } catch {
      return true;
    }
  });
  const [looking, look] = useState(0);
  const ref = useRef<HTMLDivElement>(null);
  const [view, setView] = useState(false);
  const opts = new URLSearchParams(location.search);
  const robot = opts.get("robot") ?? (living ? (online ? "on" : "demo") : null);
  const demo = !online && robot === "demo";
  const liveGuide = living && online && robot === "on";
  const suspended = !!modal || !visible || !view;
  const [released, setReleased] = useState(false);
  useEffect(() => {
    if (!liveGuide || suspended) {
      setReleased(false);
      return;
    }
    return watchReservation(get, setReleased);
  }, [liveGuide, suspended]);
  const blocked = suspended || (!demo && (liveGuide ? !released : gpuGuard(f, Date.now())));
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let inView = false;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    const refresh = () => setView(!document.hidden && inView && !reduced.matches);
    const watcher = new IntersectionObserver(([entry]) => {
      inView = !!entry?.isIntersecting;
      refresh();
    });
    watcher.observe(el);
    reduced.addEventListener("change", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      watcher.disconnect();
      reduced.removeEventListener("change", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [visible]);
  const tools = [
    { icon: Sparkles, name: "Copilot", go: () => ask() },
    { icon: Settings2, name: t("Модели", "Models"), go: () => show("models") },
    { icon: Film, name: t("Видео", "Videos"), go: () => show("videos") },
    { icon: CalendarClock, name: t("Задания", "Jobs"), go: () => show("runs") },
  ];
  return (
    <>
      {visible ? (
        <div
          ref={ref}
          className={"orbit" + (blocked ? " still" : "")}
          onMouseLeave={() => look(0)}
          onBlur={() => look(0)}
        >
          <div className="halo" aria-hidden="true" />
          {robot === "on" || demo ? (
            <Robot key={a.id} disabledMotion={blocked} demo={demo} look={looking} open={() => ask()}
              jobs={online ? f.jobs : undefined} account={a.id} observed={f.clock}/>
          ) : <div
            className="headset"
            aria-hidden="true"
            style={{
              transform: blocked
                ? "none"
                : "perspective(580px) rotateY(" + looking * 16 + "deg) rotateZ(" + looking * 4 + "deg)",
            }}
          >
            <span className="band" />
            <div className="pod">
              <div className="visor">
                <i />
                <i />
              </div>
              <em>F · 01</em>
            </div>
            <b className="ear" />
            <b className="ear right" />
            <span className="reflex" />
          </div>}
          <div className="satellites" role="group" aria-label="Factory Orbit">
            {tools.map(({ icon: Icon, name, go }, i) => (
              <button
                key={i}
                aria-label={name}
                title={name}
                onFocus={() => look(i % 2 ? 1 : -1)}
                onMouseEnter={() => look(i % 2 ? 1 : -1)}
                onClick={go}
              >
                <Icon />
                <span>{name}</span>
              </button>
            ))}
          </div>
        </div>
      ) : (
        children
      )}
      <button
        className="orbitToggle"
        aria-label={t("Показывать Orbit", "Show Orbit")}
        title={t("Сменить иллюстрацию", "Change illustration")}
        aria-pressed={visible}
        onClick={() => {
          toggle(!visible);
          try {
            localStorage.setItem("lab.orbit", visible ? "off" : "on");
          } catch {
            /* session only */
          }
        }}
      >
        {visible ? <PanelTop /> : <OrbitIcon />}
      </button>
    </>
  );
}
