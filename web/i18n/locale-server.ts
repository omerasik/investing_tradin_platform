import { cookies, headers } from "next/headers";
import { cache } from "react";
import { LOCALE_COOKIE } from "../app/lib/preferences";
import { parseLocale, type Locale } from "./translate";

/** The reader's choice, else the first language of the browser. Read once for each request. */
export const readLocale = cache(async (): Promise<Locale> =>
  parseLocale((await cookies()).get(LOCALE_COOKIE)?.value, (await headers()).get("accept-language")));
