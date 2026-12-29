import { useLayoutEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Clapperboard, Film, Mic, ScanEye, ScrollText, ShieldCheck, Text } from "lucide-react";
import type { ProvidersResponse, RoleRouting } from "../api/types";
import { useI18n } from "../i18n";
import "./showcase.css";

type Role = RoleRouting["roles"][number];

export function roleStatus(p: ProvidersResponse, role: Role, copy: (ru: string, en: string) => string) {
  const provider = p.roles.providers.find(v => v.id === role.provider);
  const model = p.roles.models.find(v => v.provider === role.provider && v.id === role.model);
  const compatible = model?.status === "active" && model.capabilities.includes(role.required_capability);
  const paid = provider?.paid || model?.paid;
  const enabled = p.paid_calls_enabled && p.paid_ai.policy.enabled;
  const mock = provider?.kind === "mock";
  const gatewayCheck = role.provider === p.gateway.id && p.gateway.state !== "CONNECTED";
  // The gateway reports NOT_CONNECTED even when a key is present but unverified.
  const key = gatewayCheck && provider?.available && !mock ? {
    NONE: copy("Нет API-ключа", "No API key"),
    UNAVAILABLE: copy("Хранилище ключей недоступно", "Key store unavailable"),
    KEYRING: copy("Ключ сохранён, доступ не проверен", "Key saved, access unverified"),
    ENVIRONMENT: copy("Ключ из окружения, доступ не проверен", "Key from environment, access unverified"),
  }[p.gateway.credential] : null;
  const issue = !provider?.available ? copy("Провайдер недоступен", "Provider unavailable")
    : mock ? copy("Имитатор для тестов", "Test simulator")
    : gatewayCheck
      ? copy("Проверьте подключение шлюза", "Check gateway connection")
    : null;
  const { policy, usage } = p.paid_ai;
  const billing = !paid || mock ? null
    : !enabled ? copy("Платные запросы выключены", "Paid calls off")
    : !model?.priced || (model.tariff && model.tariff.currency !== policy.daily_cap.currency)
      ? copy("Нужен тариф в USD", "USD rate required")
    : usage.today.amount_micros >= policy.daily_cap.amount_micros
      ? copy("Дневной лимит исчерпан", "Daily cap reached")
    : usage.this_month.amount_micros >= policy.monthly_cap.amount_micros
      ? copy("Месячный лимит исчерпан", "Monthly cap reached")
    : null;
  const match = compatible ? copy("Подходит по каталогу", "Catalog match")
    : copy("Совместимость не подтверждена", "Compatibility unverified");
  return { provider, model, compatible, paid, enabled, mock, issue, match, key, billing };
}

export function ModelShowcase({ p, value, choose }: {
  p: ProvidersResponse; value: string; choose: (id: string) => void;
}) {
  const { lang, t } = useI18n();
  const copy = (ru: string, en: string) => lang === "ru" ? ru : en;
  const [open, setOpen] = useState(false);
  const strip = useRef<HTMLDivElement>(null);
  const local = copy("На ПК · проверяется вручную", "Local · check manually");
  const cards = [
    { id: "voice", title: "Piper", caption: copy("Озвучка", "Voice"), icon: Mic, state: local },
    { id: "script", title: "Qwen3", caption: copy("Сценарий", "Script"), icon: ScrollText, state: local },
    { id: "video", title: "Wan · ComfyUI", caption: copy("Видеодубль", "Video take"), icon: Clapperboard, state: local },
    { id: "edit", title: "FFmpeg", caption: copy("Сборка MP4", "MP4 assembly"), icon: Film, state: local },
    ...p.roles.roles.map(role => {
      const { provider, model, issue, match, key, billing } = roleStatus(p, role, copy);
      return {
        id: role.role, title: model?.label || role.model, caption: t.enums.role[role.role],
        icon: { vision: ScanEye, safety: ShieldCheck, text: Text }[role.required_capability],
        state: [provider?.label || role.provider, key, issue ?? match, billing].filter(Boolean).join(" · "),
      };
    }),
  ];
  const index = cards.findIndex(c => c.id === value);

  // The select and strip share a task. Keep the strip in sync without scrolling the page.
  useLayoutEffect(() => {
    const row = strip.current;
    const card = row?.children[index];
    if (!row || !card || !open) return;
    const reveal = () => {
      const rect = card.getBoundingClientRect();
      const box = row.getBoundingClientRect();
      if (rect.left < box.left + 4) row.scrollLeft += rect.left - box.left - 4;
      else if (rect.right > box.right - 4) row.scrollLeft += rect.right - box.right + 4;
    };
    reveal();
    const observer = new ResizeObserver(reveal);
    observer.observe(row);
    return () => observer.disconnect();
  }, [open, index, lang]);

  const move = (target: number) => {
    const card = cards[target];
    if (!card) return;
    choose(card.id);
    (strip.current?.children[target] as HTMLButtonElement)?.focus({ preventScroll: true });
  };
  return <details className="kd-model-picker" onToggle={e => setOpen(e.currentTarget.open)}>
    <summary>{copy("Карточки инструментов", "Tool cards")}</summary>
    {open && <div className="kd-models">
      <header>
        <span>{copy("Выберите задачу для настройки", "Select a task to configure")}</span>
        <button type="button" disabled={index <= 0} aria-label={copy("Предыдущая задача", "Previous task")} onClick={() => move(index - 1)}><ArrowLeft size={16}/></button>
        <button type="button" disabled={index >= cards.length - 1} aria-label={copy("Следующая задача", "Next task")} onClick={() => move(index + 1)}><ArrowRight size={16}/></button>
      </header>
      <div className="kd-films" role="group" aria-label={copy("Задачи", "Tasks")} ref={strip}
        onKeyDown={e => {
          if (e.altKey || e.ctrlKey || e.metaKey) return;
          const target = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: cards.length - 1 }[e.key];
          if (target !== undefined) { e.preventDefault(); move(target); }
        }}>
        {cards.map(({ id, title, caption, state, icon: Icon }) =>
          <button type="button" key={id} onClick={() => choose(id)} aria-pressed={value === id} tabIndex={value === id ? 0 : -1}>
            <Icon size={18} aria-hidden="true"/><span>{caption}</span><strong>{title}</strong><small>{state}</small>
          </button>)}
      </div>
    </div>}
  </details>;
}
