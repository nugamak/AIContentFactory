import {
  Bot,
  CalendarDays,
  ChartColumn,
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
  ScrollText,
  Server,
  Settings,
  ShieldCheck,
  Sparkles,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";

import type { Messages } from "../i18n/en";

export type NavKey = keyof Messages["nav"]["items"];
export type NavGroup = keyof Messages["nav"]["groups"];

export interface NavItem {
  to: string;
  key: NavKey;
  icon: LucideIcon;
  /** Phase number in which the section becomes functional; 0 = a later phase; undefined = works now. */
  soon?: number;
}

export const NAV: { group: NavGroup; items: NavItem[] }[] = [
  { group: "overview", items: [{ to: "/", key: "dashboard", icon: LayoutDashboard }] },
  {
    group: "production",
    items: [
      { to: "/accounts", key: "accounts", icon: Users },
      { to: "/discovery", key: "discovery", icon: Compass },
      { to: "/content", key: "content", icon: Library },
      { to: "/planner", key: "planner", icon: CalendarDays, soon: 13 },
      { to: "/autopilot", key: "autopilot", icon: Bot, soon: 5 },
      { to: "/queue", key: "queue", icon: ListOrdered },
      { to: "/generators", key: "generators", icon: Sparkles, soon: 16 },
    ],
  },
  {
    group: "growth",
    items: [
      { to: "/analytics", key: "analytics", icon: ChartColumn, soon: 13 },
      { to: "/experiments", key: "experiments", icon: FlaskConical, soon: 14 },
      { to: "/learning", key: "learning", icon: Brain, soon: 14 },
    ],
  },
  {
    group: "brand",
    items: [
      { to: "/branding", key: "branding", icon: Palette },
      { to: "/templates", key: "templates", icon: LayoutTemplate, soon: 11 },
    ],
  },
  {
    group: "engine",
    items: [
      { to: "/providers", key: "providers", icon: Cpu },
      { to: "/connections", key: "connections", icon: Plug },
      { to: "/workers", key: "workers", icon: Server },
      { to: "/costs", key: "costs", icon: Wallet },
      { to: "/community", key: "community", icon: MessagesSquare, soon: 0 },
    ],
  },
  {
    group: "system",
    items: [
      { to: "/logs", key: "logs", icon: ScrollText },
      { to: "/security", key: "security", icon: ShieldCheck },
      { to: "/settings", key: "settings", icon: Settings },
    ],
  },
];
