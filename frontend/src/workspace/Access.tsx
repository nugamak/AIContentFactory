import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, Monitor, ShieldCheck } from "lucide-react";
import { api, ApiError } from "../api/client";
import { useLocalCopy } from "../pages/socialTools";
import "./workspace.css";

const demo = "/api/access-demo/";
type Status = {
  sandbox: true;
  state: "active" | "guest" | "expired";
  tier: "trial" | "local";
  seconds_left: number;
  expires_at: string | null;
  credits: number;
  paid_limit: number;
  price: null;
  checkout: null;
};

function hex(bytes: Uint8Array) {
  return Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
}

async function signIn() {
  const verifier = hex(crypto.getRandomValues(new Uint8Array(32)));
  const digest = hex(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier))));
  const {code} = await api<{code:string}>(demo+"begin", "POST", {digest});
  await api(demo+"exchange", "POST", {code, verifier});
}

export default function Access({ embedded = false }: { embedded?: boolean }) {
  const t = useLocalCopy();
  const [info, setInfo] = useState<Status>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<"offline" | "expired" | "failed">();
  const [verified, setVerified] = useState(false);

  async function check(action: "login" | "logout" | "verify" | "load") {
    setBusy(true);
    setError(undefined);
    setVerified(false);
    try {
      if (action === "login") await signIn();
      if (action === "logout") await api(demo+"logout", "POST");
      const data = await api<Status>(demo+"status", "POST");
      if (data.sandbox !== true || data.checkout !== null || data.price !== null ||
          data.paid_limit !== 0 || data.credits !== 0 ||
          !(["guest","active","expired"].includes(data.state))) throw new Error("Unsupported plan");
      setInfo(data);
      setVerified(action === "verify");
    } catch (e) {
      setInfo(undefined);
      setError(e instanceof ApiError && e.offline ? "offline" :
        e instanceof ApiError && e.status === 401 ? "expired" : "failed");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => { void check("load"); }, []);
  useEffect(() => {
    if (busy || info?.state !== "active") return;
    const timer = window.setTimeout(() => void check("load"), (info.seconds_left + 1) * 1000);
    return () => clearTimeout(timer);
  }, [busy, info]);

  const Heading = embedded ? "h2" : "h1";
  const active = info?.state === "active";
  const message = busy ? t("Запрос к локальному серверу…","Checking the local server…")
    : error === "offline" ? t("Сервер Factory недоступен. Запустите приложение и повторите проверку.","Factory is offline. Start the app and check again.")
    : error === "failed" ? t("Не удалось проверить доступ. Повторите проверку.","Access check failed. Try again.")
    : error === "expired" || info?.state === "expired" ? t("Тестовая сессия истекла. Войдите снова.","Test session expired. Sign in again.")
    : verified ? t("Сервер подтвердил тестовый режим. Платная подписка не подключена.","Sandbox confirmed by server. No paid subscription.")
    : active ? t("Вы вошли в тестовый кабинет.","Signed in to the test account.")
    : t("Тестовый вход действует 15 минут. Почта и пароль не нужны.","Test sign-in lasts 15 minutes. No email or password needed.");

  return <div className="workdesk desk-account">
    <div className="desk-head"><Heading>{t("Личный кабинет","My plan")}</Heading><span>{t("Тестовый режим","Sandbox")}</span></div>
    <div className="desk-grid">
      <article>
        <small><Monitor aria-hidden/> AI Content Factory</small>
        <strong>{t("Локальная студия","Local studio")}</strong>
        <p>{t("Монтаж, Daily, Review и скачивание сохранённых мастеров доступны без входа. Для генерации настройте локальные модели.","Edit, run Daily, review and download saved masters without signing in. Connect local models for generation.")}</p>
        <Link to="/providers">{t("Настроить модели","Set up models")}<ArrowUpRight aria-hidden/></Link>
        <Link to="/costs">{t("Расходы и лимиты Factory","Factory costs and limits")}<ArrowUpRight aria-hidden/></Link>
        <Link to="/accounts">{t("Перейти к проектам аккаунта","Choose an account")}<ArrowUpRight aria-hidden/></Link>
      </article>
      <article>
        <small><ShieldCheck aria-hidden/> {t("Тестовый доступ","Test access")}</small>
        <strong>{active ? t("Пробный тариф","Trial plan") : t("Вход в браузере","Browser sign-in")}</strong>
        <p role="status">{message}</p>
        {active && info.expires_at && <p>{t("До ","Until ")}<time dateTime={info.expires_at}>{new Date(info.expires_at).toLocaleTimeString()}</time></p>}
        {info && <p>{t("Тестовые кредиты","Test credits")} · {info.credits}<br/>{t("Лимит платных операций","Paid operation limit")} · {info.paid_limit}</p>}
        <div className="agent-bar">
          <button type="button" className="btn btn--primary" disabled={busy || !info} onClick={()=>void check(active?"logout":"login")}>
            {active ? t("Выйти","Sign out") : t("Войти в тестовый кабинет","Test sign-in")}
          </button>
          <button type="button" className="btn" disabled={busy} onClick={()=>void check("verify")}>{t("Проверить подписку","Check subscription")}</button>
        </div>
      </article>
    </div>
    <section>
      <h2>{t("Облачные возможности","Cloud features")}</h2>
      <p>{t("Тарифы и оплата ещё не подключены. Проверка не списывает средства и не открывает платный доступ.","Pricing and checkout are unavailable. Checking never charges you or enables paid features.")}</p>
      <button className="btn" type="button" disabled>{t("Оформить на сайте","Subscribe on the website")}</button>
    </section>
  </div>;
}
