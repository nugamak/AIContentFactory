/**
 * Lightweight i18n: typed dictionaries, no framework.
 *
 * - `t` is the dictionary object for the current language: `t.nav.dashboard`.
 *   Keys are checked at compile time; ru.ts must have exactly en.ts's shape.
 * - `f(text, vars)` fills {placeholders}; `plural(n, forms)` picks the form.
 * - Canonical backend values (AUTO_DISCOVERY, RUNNING, stage IDs) are never
 *   translated in data, only mapped for display through the `enums` section.
 * - The UI language is stored by the backend (default Russian) and cached in
 *   localStorage so the first paint is already in the right language. It is
 *   unrelated to the content / source language of an account.
 */
import { type ReactNode, createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import { en, type Messages } from "./en";
import { ru } from "./ru";

export type Lang = "ru" | "en";
export const LANGS: Lang[] = ["ru", "en"];
export const DEFAULT_LANG: Lang = "ru";
const DICTS: Record<Lang, Messages> = { ru, en };
const LOCALE: Record<Lang, string> = { ru: "ru-RU", en: "en-US" };
const STORAGE_KEY = "aicf.lang";

export type PluralForms = { one: string; few?: string; many?: string; other: string };

function readCached(): Lang {
  try {
    const v = window.localStorage.getItem(STORAGE_KEY);
    return v === "en" || v === "ru" ? v : DEFAULT_LANG;
  } catch {
    return DEFAULT_LANG;
  }
}

export function fill(text: string, vars: Record<string, string | number> = {}): string {
  return text.replace(/\{(\w+)\}/g, (m, k: string) => (k in vars ? String(vars[k]) : m));
}

export interface I18n {
  lang: Lang;
  locale: string;
  t: Messages;
  f: typeof fill;
  plural: (n: number, forms: PluralForms) => string;
  setLang: (lang: Lang) => void;
}

const Ctx = createContext<I18n | null>(null);

export function I18nProvider({ children, initial }: { children: ReactNode; initial?: Lang }) {
  const [lang, setLangState] = useState<Lang>(initial ?? readCached);

  useEffect(() => {
    document.documentElement.lang = lang;
    try {
      window.localStorage.setItem(STORAGE_KEY, lang);
    } catch {
      /* cache only */
    }
  }, [lang]);

  useEffect(() => {
    if (initial) return;
    // The backend value is the installation's choice; the cache only avoids a flash.
    api<{ language: Lang }>("/api/ui/preferences")
      .then((p) => (p.language === "ru" || p.language === "en") && setLangState(p.language))
      .catch(() => {});
  }, [initial]);

  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    void api("/api/ui/preferences", "PUT", { language: next }).catch(() => {});
  }, []);

  const value = useMemo<I18n>(() => {
    const rules = new Intl.PluralRules(LOCALE[lang]);
    return {
      lang,
      locale: LOCALE[lang],
      t: DICTS[lang],
      f: fill,
      plural: (n, forms) => {
        const cat = rules.select(n) as keyof PluralForms;
        return fill(forms[cat] ?? forms.other, { n });
      },
      setLang,
    };
  }, [lang, setLang]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useI18n(): I18n {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useI18n outside I18nProvider");
  return ctx;
}
