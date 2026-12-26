import { cookies } from "next/headers";
import { SettingsForm } from "../../components/settings-form";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import {
  DENSITY_COOKIE, INTRO_COOKIE, MARKET_COLORS_COOKIE, THEME_COOKIE,
  parseDensity, parseIntroHidden, parseMarketColors, parseTheme,
} from "../../lib/preferences";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Settings");

export default async function SettingsPage() {
  const store = await cookies();
  return (
    <>
      <WorkspaceToolbar title="Settings" subtitle="How the platform looks in this browser. Changes apply at once." />
      <SettingsForm
        theme={parseTheme(store.get(THEME_COOKIE)?.value)}
        density={parseDensity(store.get(DENSITY_COOKIE)?.value)}
        marketColors={parseMarketColors(store.get(MARKET_COLORS_COOKIE)?.value)}
        introHidden={parseIntroHidden(store.get(INTRO_COOKIE)?.value)}
      />
    </>
  );
}
