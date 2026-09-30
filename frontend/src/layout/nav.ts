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

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Phase in which the section becomes functional; undefined = works now. */
  soon?: string;
}

export const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Overview", items: [{ to: "/", label: "Dashboard", icon: LayoutDashboard }] },
  {
    group: "Production",
    items: [
      { to: "/accounts", label: "Accounts", icon: Users },
      { to: "/discovery", label: "Discovery", icon: Compass },
      { to: "/content", label: "Content Library", icon: Library },
      { to: "/planner", label: "Content Planner", icon: CalendarDays, soon: "Phase 13" },
      { to: "/autopilot", label: "Autopilot", icon: Bot, soon: "Phase 5" },
      { to: "/queue", label: "Queue", icon: ListOrdered },
      { to: "/generators", label: "Generators", icon: Sparkles, soon: "Phase 16" },
    ],
  },
  {
    group: "Growth",
    items: [
      { to: "/analytics", label: "Analytics", icon: ChartColumn, soon: "Phase 13" },
      { to: "/experiments", label: "Experiments", icon: FlaskConical, soon: "Phase 14" },
      { to: "/learning", label: "Learning", icon: Brain, soon: "Phase 14" },
    ],
  },
  {
    group: "Brand",
    items: [
      { to: "/branding", label: "Branding", icon: Palette },
      { to: "/templates", label: "Templates", icon: LayoutTemplate, soon: "Phase 11" },
    ],
  },
  {
    group: "Engine",
    items: [
      { to: "/providers", label: "AI Providers", icon: Cpu },
      { to: "/connections", label: "Connections", icon: Plug },
      { to: "/workers", label: "Workers", icon: Server },
      { to: "/costs", label: "Costs", icon: Wallet },
      { to: "/community", label: "Community", icon: MessagesSquare, soon: "Later" },
    ],
  },
  {
    group: "System",
    items: [
      { to: "/logs", label: "Logs", icon: ScrollText },
      { to: "/security", label: "Security", icon: ShieldCheck },
      { to: "/settings", label: "Settings", icon: Settings },
    ],
  },
];
