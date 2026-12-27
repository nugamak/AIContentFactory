import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { Account, Job } from "../api/types";
import { useI18n } from "../i18n";
import { accountPath } from "../layout/AccountContext";
import { Robot, type StageProps } from "./Robot";
import { useGuideMotion } from "./useGuideMotion";
import "./stage.css";
import "./home.css";

const preference = "aicf.home.robot";
export function useHomeGuide() {
  const [enabled, setEnabled] = useState(() => {
    try { return localStorage.getItem(preference) === "on"; }
    catch { return false; }
  });
  const toggle = () => {
    setEnabled(!enabled);
    try { localStorage.setItem(preference, enabled ? "off" : "on"); }
    catch { /* Blocked storage only affects persistence. */ }
  };
  return { enabled, toggle };
}

type Renderer = typeof import("./director.mjs");
type Actor = ReturnType<Renderer["direct"]>;

function AutoStage({ target, quiet, event, fail }: StageProps & { fail: () => void }) {
  const [renderer, setRenderer] = useState<Renderer>();
  const canvas = useRef<HTMLCanvasElement>(null);
  const actor = useRef<Actor | null>(null);
  useEffect(() => {
    if (quiet || renderer) return;
    let current = true;
    void import("./director.mjs").then(
      module => { if (current) setRenderer(module); },
      () => { if (current) fail(); },
    );
    return () => { current = false; };
  }, [quiet, renderer, fail]);

  useEffect(() => {
    const button = target.current;
    if (!button) return;
    const stage = canvas.current;
    button.dataset.guide = stage && renderer ? "live" : "svg";
    if (!stage || !renderer) return;
    const instance = renderer.direct(button, stage, false, false, fail);
    actor.current = instance;
    const stop = renderer.watchWork(button, null, instance.pause);
    return () => {
      stop();
      instance.release();
      actor.current = null;
    };
  }, [quiet, renderer, target, fail]);
  useEffect(() => { actor.current?.task(event); }, [event, quiet, renderer]);
  return quiet || !renderer ? null : <canvas ref={canvas} className="kd-stage" aria-hidden="true" />;
}

function read<T>(path: string, signal: AbortSignal) {
  return api<T>("/api/" + path, "GET", undefined, { signal });
}

export function HomeGuide({ account, jobs, updated }: {
  account?: Account;
  jobs?: Job[];
  updated: number;
}) {
  const { t, f } = useI18n();
  const go = useNavigate();
  const ref = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  const fail = useCallback(() => setFailed(true), []);
  const allowed = useGuideMotion(ref, !failed, read);
  const caption = account ? t.dashboard.openGuide : t.nav.items.accounts;
  return (
    <div className="home-guide orbit" ref={ref}>
      <Robot disabledMotion={!allowed} demo={false} look={0}
        account={account?.id ?? ""} jobs={account ? jobs : undefined} observed={updated}
        stage={props => <AutoStage {...props} fail={fail} />}
        label={account ? f(t.dashboard.guideLabel, { name: account.name }) : caption}
        caption={<span className="home-guide__caption">{caption} <span aria-hidden="true">→</span></span>}
        open={() => go(account ? accountPath(account.slug, "workspace") + "?tab=agent" : "/accounts")} />
    </div>
  );
}
