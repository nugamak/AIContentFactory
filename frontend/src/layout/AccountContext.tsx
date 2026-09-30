import { type ReactNode, createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useAccounts } from "../api/hooks";
import type { Account } from "../api/types";

interface AccountContextValue {
  slug: string | null;
  account: Account | null;
  accounts: Account[];
  setSlug: (slug: string) => void;
}

const Ctx = createContext<AccountContextValue>({ slug: null, account: null, accounts: [], setSlug: () => {} });
const STORAGE_KEY = "aicf.account";

function readStored(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

/** The account the viewer is working in. Remembered per browser (a convenience, not state). */
export function AccountProvider({ children }: { children: ReactNode }) {
  const { data } = useAccounts();
  const accounts = useMemo(() => data ?? [], [data]);
  const [slug, setSlugState] = useState<string | null>(readStored);

  useEffect(() => {
    if (!accounts.length) return;
    // Functional update: a page may have picked an account in this same render pass.
    setSlugState((cur) => (cur && accounts.some((a) => a.slug === cur) ? cur : (accounts[0]?.slug ?? null)));
  }, [accounts]);

  const setSlug = useCallback((next: string) => {
    setSlugState(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      /* storage blocked: selection still works for this session */
    }
  }, []);

  const account = accounts.find((a) => a.slug === slug) ?? null;
  const value = useMemo(() => ({ slug, account, accounts, setSlug }), [slug, account, accounts, setSlug]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useCurrentAccount = () => useContext(Ctx);
