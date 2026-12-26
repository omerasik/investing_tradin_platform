import { CircleAlert } from "lucide-react";
import { BrandMark } from "../components/shell/brand-mark";
import { LanguageButton } from "../components/shell/language-button";
import { buttonClass } from "../components/ui/button";
import { PRODUCT_NAME } from "../lib/brand";
import { titled } from "../lib/page-title";

export const generateMetadata = titled("Sign in");

interface LoginPageProps {
  searchParams?: Promise<{ error?: string }>;
}

/**
 * Operator sign-in. The credential is posted to the server route, which sets an
 * HttpOnly session cookie; nothing about the credential is kept in the browser.
 * The page states the product boundary before anything else: research and paper only.
 */
export default async function LoginPage(props: LoginPageProps) {
  const searchParams = await props.searchParams;
  const rawError = searchParams?.error;
  const error = typeof rawError === "string" ? rawError : undefined;

  return (
    <main id="main-content" className="ui flex min-h-dvh w-full items-center justify-center bg-bg px-4 py-10">
      <div className="w-full max-w-[360px]">
        <div className="mb-7">
          <div className="flex items-start justify-between"><BrandMark className="size-10" /><LanguageButton /></div>
          <h1 className="ui m-0 mt-4 text-2xl font-semibold tracking-[-0.015em] text-fg">{PRODUCT_NAME}</h1>
          <p className="ui m-0 mt-1 text-base text-fg-muted">Research investments and test ideas against recorded data.</p>
        </div>

        <section className="ui" aria-label="Operator Authentication">
          {error ? (
            <div className="error-banner ui mb-4 flex items-start gap-2 rounded-md bg-negative-soft px-3 py-2.5 text-sm text-negative-fg" role="alert" aria-live="polite">
              <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              <span>{error}</span>
            </div>
          ) : null}

          <form action="/api/auth/login" method="POST" className="ui space-y-4">
            <div className="space-y-1.5">
              <label htmlFor="credential-input" className="ui block text-sm font-medium text-fg">
                Operator Access Credential
              </label>
              <input
                id="credential-input"
                name="credential"
                type="password" // pragma: allowlist secret
                className="ui h-10 w-full rounded-md border border-line-strong bg-surface px-3 text-base text-fg focus-visible:border-accent"
                aria-describedby="credential-hint"
                autoComplete="current-password" // pragma: allowlist secret
                autoFocus
                required
              />
              <p id="credential-hint" className="ui m-0 text-xs text-fg-subtle">The view credential set when this installation was configured.</p>
            </div>

            <button type="submit" className={buttonClass({ variant: "primary", size: "md", className: "w-full" })}>
              Sign in
            </button>
          </form>
        </section>

        <p className="ui mb-0 mt-7 border-t border-line pt-4 text-sm text-fg-muted">
          Live trading: disabled. This is for research and paper trading; no page can place a real order.
        </p>
      </div>
    </main>
  );
}
