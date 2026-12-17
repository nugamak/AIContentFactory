import {
  Bot,
  Clapperboard,
  CalendarDays,
  CalendarRange,
  ChartColumn,
  CircleUser,
  Compass,
  Cpu,
  FlaskConical,
  Brain,
  LayoutDashboard,
  LayoutTemplate,
  Library,
  ListOrdered,
  MessagesSquare,
  Palette,
  Plug,
  Radio,
  PanelsTopLeft,
  ScanFace,
  ScrollText,
  Server,
  Settings,
  ShieldCheck,
  Sparkles,
  Users,
  Wallet,
  WandSparkles,
  type LucideIcon,
} from "lucide-react";

import type { Messages } from "../i18n/en";

export type NavKey = keyof Messages["nav"]["items"];
/** A section the UI knows about but no phase has delivered yet. */
export type UpcomingKey = keyof Messages["soon"]["sections"];

export interface NavItem {
  /** Account sections: the path under /a/&lt;slug&gt;/. Whole-factory sections: the absolute path. */
  to: string;
  key: NavKey;
  icon: LucideIcon;
  /** Phase number in which the section becomes functional; 0 = a later phase; undefined = works now. */
  soon?: number;
}

/**
 * Account sections whose phase has not landed. They are hidden from the menu
 * unless the owner asks for them, and they keep their routes (spec §7).
 */
export const UPCOMING: (NavItem & { key: UpcomingKey; soon: number })[] = [
  { to: "planner", key: "planner", icon: CalendarRange, soon: 13 },
  { to: "generators", key: "generators", icon: WandSparkles, soon: 16 },
  { to: "templates", key: "templates", icon: PanelsTopLeft, soon: 11 },
  { to: "analytics", key: "analytics", icon: ChartColumn, soon: 13 },
  { to: "experiments", key: "experiments", icon: FlaskConical, soon: 14 },
  { to: "learning", key: "learning", icon: Brain, soon: 14 },
  { to: "community", key: "community", icon: MessagesSquare, soon: 0 },
];

export const MANAGEMENT_TABS = ["overview", "platforms", "schedule", "budget", "settings"] as const;

/** Sections of one Content Account; they live under /a/&lt;slug&gt;/ (spec §7 scope list). */
export const ACCOUNT_NAV: NavItem[] = [
  { to: "overview", key: "overview", icon: CircleUser },
  { to: "workspace", key: "workspace", icon: Sparkles },
  { to: "daily", key: "daily", icon: CalendarDays },
  { to: "autopilot", key: "autopilot", icon: Bot },
  { to: "discovery", key: "discovery", icon: Compass },
  { to: "creative-library", key: "creativeLibrary", icon: LayoutTemplate },
  { to: "avatar", key: "avatarStudio", icon: ScanFace },
  { to: "review", key: "review", icon: Clapperboard },
  { to: "content", key: "content", icon: Library },
  { to: "social", key: "socialHub", icon: Radio },
  { to: "branding", key: "branding", icon: Palette },
  ...UPCOMING,
];

/** Sections that cover the whole factory, not one account (spec §7 scope list). */
export const FACTORY_NAV: NavItem[] = [
  { to: "/", key: "dashboard", icon: LayoutDashboard },
  { to: "/accounts", key: "accounts", icon: Users },
  { to: "/queue", key: "queue", icon: ListOrdered },
  { to: "/providers", key: "providers", icon: Cpu },
  { to: "/connections", key: "connections", icon: Plug },
  { to: "/workers", key: "workers", icon: Server },
  { to: "/costs", key: "costs", icon: Wallet },
  { to: "/logs", key: "logs", icon: ScrollText },
  { to: "/security", key: "security", icon: ShieldCheck },
  { to: "/settings", key: "settings", icon: Settings },
];
