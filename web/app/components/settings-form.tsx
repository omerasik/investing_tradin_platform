"use client";

import { useContext, useState } from "react";
import { INTRO_COOKIE, preferenceCookie, type Density, type MarketColors, type Theme } from "../lib/preferences";
import { LocaleContext } from "../../i18n/locale-context";
import type { Locale } from "../../i18n/translate";
import { chooseLanguage } from "./shell/language-button";
import { applyDensity, applyMarketColors, applyTheme, useTheme } from "./shell/theme-menu";
import { Change } from "./ui/change";
import { buttonClass } from "./ui/button";

type Option<T extends string> = { value: T; label: string; hint?: string };

/** A setting with a few choices: native radio buttons, so keyboard and screen readers need nothing extra. */
function Choice<T extends string>({ name, legend, help, options, value, onChange, children }: {
  name: string; legend: string; help: string; options: readonly Option<T>[]; value: T; onChange: (value: T) => void; children?: React.ReactNode;
}) {
  return (
    <fieldset className="ui m-0 grid gap-x-8 gap-y-3 border-0 border-t border-line-subtle p-0 py-5 md:grid-cols-[240px_minmax(0,1fr)]">
      <div>
        <legend className="ui float-left w-full p-0 text-base font-medium text-fg">{legend}</legend>
        <p className="ui clear-both m-0 pt-0.5 text-sm text-fg-muted">{help}</p>
      </div>
      <div>
        <div className="flex flex-wrap gap-2">
          {options.map((option) => (
            <label key={option.value} className="ui flex min-w-[128px] cursor-pointer items-start gap-2.5 rounded-md border border-line bg-surface px-3 py-2 hover:border-line-strong has-checked:border-accent has-checked:bg-accent-soft has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-accent">
              <input type="radio" name={name} value={option.value} checked={value === option.value} onChange={() => onChange(option.value)}
                className="ui mt-[3px] size-3.5 shrink-0 accent-accent-solid outline-none" />
              <span>
                <span className="block text-sm font-medium text-fg">{option.label}</span>
                {option.hint ? <span className="block text-xs text-fg-subtle">{option.hint}</span> : null}
              </span>
            </label>
          ))}
        </div>
        {children}
      </div>
    </fieldset>
  );
}

export function SettingsForm(initial: { theme: Theme; density: Density; marketColors: MarketColors; introHidden: boolean }) {
  const theme = useTheme(initial.theme);
  const [density, setDensity] = useState(initial.density);
  const [colors, setColors] = useState(initial.marketColors);
  const [introHidden, setIntroHidden] = useState(initial.introHidden);
  const locale = useContext(LocaleContext);
  return (
    <div className="ui max-w-[920px] border-b border-line-subtle">
      <Choice<Locale> name="language" legend="Language" help="The language of the pages. Names, codes and what you typed stay as they are." value={locale} onChange={chooseLanguage}
        options={[{ value: "en", label: "English" }, { value: "tr", label: "Türkçe" }]} />
      <Choice name="theme" legend="Theme" help="Follow this device, or always use one." value={theme} onChange={applyTheme}
        options={[{ value: "system", label: "System", hint: "Follows this device" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" }]} />
      <Choice name="density" legend="Table density" help="Compact fits more rows on the screen." value={density}
        onChange={(next) => { setDensity(next); applyDensity(next); }}
        options={[{ value: "comfortable", label: "Comfortable" }, { value: "compact", label: "Compact" }]} />
      <Choice name="market-colors" legend="Rise and fall colours" help="Blue and orange are easier to tell apart with red–green colour blindness. Signs and arrows are always shown."
        value={colors} onChange={(next) => { setColors(next); applyMarketColors(next); }}
        options={[{ value: "green-red", label: "Green and red" }, { value: "blue-orange", label: "Blue and orange" }]}>
        <p className="ui m-0 mt-3 flex gap-5 text-sm text-fg-subtle">Example: <Change fraction="0.0125" /> <Change fraction="-0.0125" /></p>
      </Choice>
      <div className="grid gap-x-8 gap-y-3 border-t border-line-subtle py-5 md:grid-cols-[240px_minmax(0,1fr)]">
        <div>
          <h2 className="ui m-0 text-base font-medium text-fg">Introduction on Home</h2>
          <p className="ui m-0 pt-0.5 text-sm text-fg-muted">The list of things you can do.</p>
        </div>
        <div>
          <button type="button" className={buttonClass({ variant: "secondary" })} disabled={!introHidden}
            onClick={() => { document.cookie = preferenceCookie(INTRO_COOKIE, "shown", location.protocol === "https:"); setIntroHidden(false); }}>
            {introHidden ? "Show it again" : "Shown on Home"}
          </button>
        </div>
      </div>
      <p className="ui m-0 border-t border-line-subtle py-4 text-sm text-fg-subtle">These choices are kept in this browser only.</p>
    </div>
  );
}
