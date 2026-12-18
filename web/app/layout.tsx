import "@fontsource-variable/inter";
import "./globals.css";
import { cookies } from "next/headers";
import { THEME_COOKIE, parseTheme } from "./lib/preferences";

export const metadata = {
  title: { default: "Trade Investing Panel", template: "%s · Trade Investing Panel" },
  description: "Research and paper-trading workstation",
};

export default async function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  // The theme is a display preference read server-side, so the first paint already uses it.
  const theme = parseTheme((await cookies()).get(THEME_COOKIE)?.value);
  return (
    <html lang="en" data-theme={theme}>
      <body>
        <a className="skip-link" href="#main-content">Skip to main content</a>
        {children}
      </body>
    </html>
  );
}
