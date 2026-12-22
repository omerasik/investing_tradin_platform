import "@fontsource-variable/ibm-plex-sans/standard.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "@fontsource/ibm-plex-mono/latin-500.css";
import "./globals.css";
import type { Metadata } from "next";
import { cookies } from "next/headers";
import { PRODUCT_NAME, PRODUCT_TAGLINE } from "./lib/brand";
import { DENSITY_COOKIE, MARKET_COLORS_COOKIE, THEME_COOKIE, parseDensity, parseMarketColors, parseTheme } from "./lib/preferences";

export const metadata: Metadata = {
  title: { default: PRODUCT_NAME, template: `%s · ${PRODUCT_NAME}` },
  description: `${PRODUCT_TAGLINE}: research and paper trading only`,
};

export default async function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  // Display preferences are read server-side, so the first paint already uses them. With the
  // system theme no attribute is set and the stylesheet follows the operating system.
  const store = await cookies();
  const theme = parseTheme(store.get(THEME_COOKIE)?.value);
  return (
    <html
      lang="en"
      data-theme={theme === "system" ? undefined : theme}
      data-density={parseDensity(store.get(DENSITY_COOKIE)?.value)}
      data-market-colors={parseMarketColors(store.get(MARKET_COLORS_COOKIE)?.value)}
    >
      <body>
        <a className="skip-link" href="#main-content">Skip to main content</a>
        {children}
      </body>
    </html>
  );
}
