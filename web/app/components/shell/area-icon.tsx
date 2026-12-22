import {
  Activity, BookOpen, Bookmark, Briefcase, Building2, Calculator, ChartCandlestick, ClipboardList, Database, FlaskConical,
  History, House, Newspaper, NotebookPen, Settings2, ShieldAlert, SlidersHorizontal, type LucideIcon,
} from "lucide-react";
import type { AreaId } from "../../lib/navigation";

export const AREA_ICONS: Record<AreaId, LucideIcon> = {
  home: House,
  screener: SlidersHorizontal,
  instruments: Building2,
  charts: ChartCandlestick,
  news: Newspaper,
  theses: NotebookPen,
  portfolios: Briefcase,
  watchlist: Bookmark,
  "trade-planner": Calculator,
  "strategy-lab": FlaskConical,
  backtests: History,
  paper: ClipboardList,
  risk: ShieldAlert,
  data: Database,
  system: Activity,
  learn: BookOpen,
  settings: Settings2,
};
