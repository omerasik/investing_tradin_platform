import { CircleAlert, LockKeyhole, ShieldCheck } from "lucide-react";
import { BrandMark } from "../components/shell/brand-mark";
import { buttonClass } from "../components/ui/button";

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
      <div className="w-full max-w-[380px]">
        <div className="mb-6 flex items-center gap-3">
          <BrandMark className="size-9" />
          <div className="min-w-0">
            <h1 className="ui m-0 text-lg font-semibold tracking-tight text-fg">Trade Investing Panel</h1>
            <p className="ui m-0 text-xs text-fg-muted">Research workstation · Operator sign-in</p>
          </div>
        </div>

        <section className="ui rounded-lg border border-line bg-surface p-5 shadow-[0_1px_0_0_var(--color-line-subtle)]" aria-label="Operator Authentication">
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <span className="ui inline-flex items-center gap-1.5 rounded-sm border border-positive/30 bg-positive-soft px-1.5 py-px text-2xs font-semibold tracking-wide text-positive-fg">
              <ShieldCheck aria-hidden="true" className="size-3.5" />
              LIVE TRADING: DISABLED
            </span>
            <span className="ui text-2xs font-semibold tracking-wide text-fg-subtle">RESEARCH / PAPER ONLY</span>
          </div>

          {error ? (
            <div className="error-banner ui mb-4 flex items-start gap-2 rounded-md border border-negative/35 bg-negative-soft px-3 py-2 text-xs text-negative-fg" role="alert" aria-live="polite">
              <CircleAlert aria-hidden="true" className="mt-px size-4 shrink-0" />
              <span>{error}</span>
            </div>
          ) : null}

          <form action="/api/auth/login" method="POST" className="ui space-y-4">
            <div className="space-y-1.5">
              <label htmlFor="credential-input" className="ui block text-xs font-medium text-fg">
                Operator Access Credential
              </label>
              <div className="relative">
                <LockKeyhole aria-hidden="true" className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-fg-subtle" />
                <input
                  id="credential-input"
                  name="credential"
                  type="password" // pragma: allowlist secret
                  className="ui h-9 w-full rounded-md border border-line bg-surface-2 pr-3 pl-8 text-sm text-fg placeholder:text-fg-subtle focus-visible:border-accent"
                  placeholder="Enter view credential"
                  autoComplete="current-password" // pragma: allowlist secret
                  required
                />
              </div>
            </div>

            <button type="submit" className={buttonClass({ variant: "primary", size: "md", className: "w-full" })}>
              Sign In
            </button>
          </form>
        </section>

        <p className="ui mt-4 text-center text-2xs leading-relaxed text-fg-subtle">
          Access is checked on the server and kept in an HttpOnly session.
          <br />
          This console has no order placement or live-execution control.
        </p>
      </div>
    </main>
  );
}
