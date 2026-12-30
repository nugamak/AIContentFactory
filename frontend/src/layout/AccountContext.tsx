import { type ReactNode, createContext, useContext, useEffect, useMemo, useState } from "react";
import { useLocation } from "react-router-dom";
import { useAccounts } from "../api/hooks";
import type { Account } from "../api/types";

interface AccountContextValue {
  /** The account in the URL; null on a whole-factory page. */
  slug: string | null;
  account: Account | null;
  accounts: Account[];
  accountsStatus: ReturnType<typeof useAccounts>["status"];
  /** Where "this account" links point: the URL account, else the last one used. */
  target: string | null;
  /** The sub-page inside the account, e.g. "discovery"; "overview" outside an account. */
  section: string;
}

const EMPTY: AccountContextValue = { slug: null, account: null, accounts: [], accountsStatus: "pending", target: null, section: "overview" };
const Ctx = createContext<AccountContextValue>(EMPTY);
const STORAGE_KEY = "aicf.account";

/** Account switches retain a view, never a record, cursor, preset or fragment. */
export function accountSwitchPath(slug: string, section: string, search: string) {
  const path = accountPath(slug, section);
  const params = new URLSearchParams(search);
  const tab = params.get("tab");
  if (section === "workspace" && (tab === "projects" || tab === "skills" || tab === "models" || tab === "agent"))
    return path + "?tab=" + tab;
  const view = params.get("view");
  if (section === "workflow-studio" && (view === "board" || view === "runs" || view === "video"))
    return path + "?view=" + view;
  return path;
}

function readStored(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

/** The /a/&lt;slug&gt;/&lt;section&gt;/... parts of a path, or nulls for a whole-factory page. */
export function accountRoute(pathname: string): { slug: string | null; section: string } {
  const [, prefix, slug, section] = pathname.split("/");
  if (prefix !== "a" || !slug) return { slug: null, section: "overview" };
  return { slug, section: section || "overview" };
}

export const accountPath = (slug: string, section = "overview") => `/a/${slug}/${section}`;

/**
 * The account the viewer is working in. The URL is the only source of truth
 * (spec §7); the browser remembers the last account so that links on
 * whole-factory pages have a target, never as state.
 */
export function AccountProvider({ children }: { children: ReactNode }) {
  const { data, status: accountsStatus } = useAccounts();
  const accounts = useMemo(() => data ?? [], [data]);
  const { slug, section } = accountRoute(useLocation().pathname);
  const [remembered, setRemembered] = useState<string | null>(readStored);

  useEffect(() => {
    // Remember only an account the factory lists, so a mistyped link cannot replace it.
    if (!slug || !accounts.some((a) => a.slug === slug)) return;
    setRemembered(slug);
    try {
      window.localStorage.setItem(STORAGE_KEY, slug);
    } catch {
      /* storage blocked: the URL still carries the account */
    }
  }, [slug, accounts]);

  const value = useMemo(() => {
    const known = (s: string | null) => (s && accounts.some((a) => a.slug === s) ? s : null);
    const target = known(slug) ?? known(remembered) ?? accounts[0]?.slug ?? null;
    return { slug, account: accounts.find((a) => a.slug === slug) ?? null, accounts, accountsStatus, target, section };
  }, [slug, section, accounts, accountsStatus, remembered]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useCurrentAccount = () => useContext(Ctx);
