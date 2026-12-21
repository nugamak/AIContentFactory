import { createContext, useContext } from "react";
import type { Text, Id, Shelf, Doc, Draft } from "./graph";
import type { Feed, Profile } from "./data";
import type { Recipe } from "./graph";
import type { Proposal } from "./assistant";
export type Layer =
  | "ai"
  | "models"
  | "test"
  | "menu"
  | "home"
  | "files"
  | "search"
  | "settings"
  | "events"
  | "runs"
  | "stop"
  | "account"
  | "copy"
  | "rename"
  | "videos"
  | "tools"
  | "publish"
  | "resources"
  | "start"
  | "handoff"
  | "node"
  | "rights"
  | "brief"
  | "versions";
export type Studio = {
  landing: boolean;
  board: (home?: boolean) => void;
  start: (recipe: Recipe) => void;
  seed: string;
  ask: (question?: string) => void;
  apply: (proposal: Proposal) => void;
  files: Record<string, string>;
  attachMedia: (slot: number, file?: File) => Promise<void>;
  t: Text;
  en: boolean;
  variant: "A" | "B";
  pro: boolean;
  flow: Doc;
  s: Shelf;
  f: Feed;
  a: Profile;
  accounts: Profile[];
  node: Id;
  openExisting: (k: "story" | "cut" | "blank" | "saved") => void;
  test: (k: Id) => void;
  failed: boolean;
  modal: Layer | null;
  online: boolean;
  switchTo: (s: string) => void;
  setMode: (p: boolean) => void;
  setVariant: (v: "A" | "B") => void;
  toggleLang: () => void;
  show: (p: Layer | null) => void;
  edit: (n: Id) => void;
  update: (d: Partial<Draft>) => void;
  store: (s: Shelf) => boolean;
  copy: (p: Profile) => void;
  checkpoint: (type: "save" | "check", restore?: Draft) => void;
  reload: () => void;
  announce: (s: string) => void;
};
export const Ctx = createContext<Studio | null>(null);
export const useStudio = () => useContext(Ctx)!;
