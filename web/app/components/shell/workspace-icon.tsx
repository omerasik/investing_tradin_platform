import {
  ChartCandlestick, ChartPie, Database, FlaskConical, Landmark, LayoutDashboard, NotebookPen, Radar, type LucideIcon,
} from "lucide-react";
import type { WorkspaceId } from "../../lib/navigation";

export const WORKSPACE_ICONS: Record<WorkspaceId, LucideIcon> = {
  overview: LayoutDashboard,
  markets: ChartCandlestick,
  research: FlaskConical,
  opportunities: Radar,
  investing: Landmark,
  "portfolio-risk": ChartPie,
  paper: NotebookPen,
  "data-system": Database,
};
