/** How numbers, dates and sizes are written. The same everywhere, whatever the browser's language. */

const LOCALE = "en-GB";

const whole = new Intl.NumberFormat(LOCALE);
const dayAndMonth = new Intl.DateTimeFormat(LOCALE, { day: "numeric", month: "short" });
const fullDay = new Intl.DateTimeFormat(LOCALE, {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const fullTime = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium", timeStyle: "short" });
const toTheSecond = new Intl.DateTimeFormat(LOCALE, { dateStyle: "medium", timeStyle: "medium" });

const list = new Intl.ListFormat(LOCALE, { type: "conjunction" });

const placesByCurrency = new Map<string, number>();

/** How many decimals the amounts in a currency have. */
export function placesOf(currency: string | null): number {
  if (!currency) return 2;
  let places = placesByCurrency.get(currency);
  if (places === undefined) {
    try {
      const format = new Intl.NumberFormat(LOCALE, { style: "currency", currency });
      places = format.resolvedOptions().maximumFractionDigits ?? 2;
    } catch {
      places = 2;
    }
    placesByCurrency.set(currency, places);
  }
  return places;
}

const formats = new Map<number, Intl.NumberFormat>();

/** One is made for each number of decimals and kept, because making it takes the longest. */
function withPlaces(places: number): Intl.NumberFormat {
  let format = formats.get(places);
  if (!format) {
    const digits = { minimumFractionDigits: places, maximumFractionDigits: places };
    format = new Intl.NumberFormat(LOCALE, digits);
    formats.set(places, format);
  }
  return format;
}

/** "1234.5" in euros is "1,234.50". Digits that were read are never rounded away. */
export function amount(value: string, currency: string | null = null): string {
  const usual = placesOf(currency);
  const text = usual === 3 ? short(value) : clear(short(value));
  const places = Math.max(usual, text.split(".")[1]?.length ?? 0);
  return withMinus(withPlaces(places).format(value as Intl.StringNumericLiteral));
}

/** How much of something: "10.000" is ten. */
export function quantity(value: string): string {
  return withMinus(clear(short(value)));
}

/** A percentage. */
export function rate(value: string): string {
  return withMinus(short(value));
}

/** Without the zeros that a database adds. */
function short(value: string): string {
  return value.includes(".") ? value.replace(/\.?0+$/, "") : value;
}

/** "1.234" is a thousand to half of the world, "1.2340" to nobody. */
function clear(value: string): string {
  return /^-?[1-9]\d{0,2}\.\d{3}$/.test(value) ? `${value}0` : value;
}

function withMinus(written: string): string {
  return written.replace("-", "−");
}

export function number(value: number): string {
  return whole.format(value);
}

export function count(value: number, one: string, many = `${one}s`): string {
  return `${whole.format(value)} ${value === 1 ? one : many}`;
}

/** "a, b and c". */
export function listing(names: readonly string[]): string {
  return list.format(names);
}

/** A calendar day such as "2026-04-03", with the month in letters. */
export function day(iso: string): string {
  return fullDay.format(new Date(`${iso}T00:00:00Z`));
}

export function time(iso: string): string {
  return fullTime.format(new Date(iso));
}

/** For a history, where several things happen within a minute. */
export function exactTime(iso: string): string {
  return toTheSecond.format(new Date(iso));
}

export function ago(iso: string, now: Date = new Date()): string {
  const then = new Date(iso);
  const minutes = Math.floor((now.getTime() - then.getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const days = Math.round((startOfDay(now) - startOfDay(then)) / 86_400_000);
  if (days === 0) return `${Math.floor(minutes / 60)} h ago`;
  if (days === 1) return "yesterday";
  if (days < 7) return `${days} days ago`;
  const short = dayAndMonth.format(then);
  return then.getFullYear() === now.getFullYear() ? short : `${short} ${then.getFullYear()}`;
}

function startOfDay(date: Date): number {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
}

export function duration(seconds: number): string {
  if (seconds < 10) return `${Number(seconds.toFixed(1))} s`;
  const total = Math.round(seconds);
  if (total < 60) return `${total} s`;
  const [hours, minutes, rest] = [
    Math.floor(total / 3600),
    Math.floor((total % 3600) / 60),
    total % 60,
  ];
  if (hours) return minutes ? `${hours} h ${minutes} min` : `${hours} h`;
  return rest ? `${minutes} min ${rest} s` : `${minutes} min`;
}

export function fileSize(bytes: number): string {
  if (bytes < 1_000_000) return `${whole.format(Math.ceil(bytes / 1000 - 0.5) || +(bytes > 0))} KB`;
  const [size, unit] = bytes < 1_000_000_000 ? [bytes / 1e6, "MB"] : [bytes / 1e9, "GB"];
  return `${size < 10 ? Number(size.toFixed(1)) : Math.round(size)} ${unit}`;
}

type Place = { page: number; last?: number; sheet?: string | null; row?: number | null };

/**
 * Where something is in its file. In a workbook that is a sheet and a row instead of a page. A
 * line never breaks between "row" and its number.
 */
export function place({ page, last = page, sheet, row }: Place): string {
  const inWorkbook = [sheet && `sheet ${sheet}`, row && `row\u00a0${row}`];
  if (sheet || row) return inWorkbook.filter(Boolean).join(", ");
  return page === last
    ? `page\u00a0${whole.format(page)}`
    : `pages\u00a0${whole.format(page)}–${whole.format(last)}`;
}
