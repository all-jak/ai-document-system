/**
 * Turning what people type, or click on the page, into the plain values the API takes.
 * Whatever can be read in more than one way is reported instead of guessed.
 */

const MONTHS = new Map(
  [
    ["january", "jan", "januar", "janvier", "enero", "gennaio", "januari"],
    ["february", "feb", "februar", "février", "febrero", "febbraio", "februari"],
    ["march", "mar", "märz", "mars", "marzo", "maart"],
    ["april", "apr", "avril", "abril", "aprile"],
    ["may", "mai", "mayo", "maggio", "mei"],
    ["june", "jun", "juni", "juin", "junio", "giugno"],
    ["july", "jul", "juli", "juillet", "julio", "luglio"],
    ["august", "aug", "août", "agosto", "augustus"],
    ["september", "sep", "sept", "septembre", "septiembre", "settembre"],
    ["october", "oct", "oktober", "okt", "octobre", "octubre", "ottobre"],
    ["november", "nov", "novembre", "noviembre"],
    ["december", "dec", "dezember", "dez", "décembre", "diciembre", "dicembre"],
  ].flatMap((names, index) => names.map((name) => [name, index + 1] as const)),
);

export type DateReading = { date: string } | { either: [string, string] };
export type NumberReading = { number: string } | { either: [string, string] };

/**
 * What a mark stands for that is the only one in a number and has three digits behind it: "1.234"
 * can be a thousand or little more than one.
 */
export type Marks = Readonly<Record<"." | ",", "thousands" | "decimals" | "unclear">>;

export const UNCLEAR: Marks = { ".": "unclear", ",": "unclear" };
export const MONEY: Marks = { ".": "thousands", ",": "thousands" };
export const RATE: Marks = { ".": "decimals", ",": "decimals" };

/** Currencies and units. "Rs." and "S/." have a dot of their own. */
const WORDS = String.raw`(?:[^\d.,()-]|(?<=[\p{L}/])\.)*`;
const DIGITS = String.raw`[.,]?\d(?:[\d.,'’ \u00a0\u202f]*\d)?`;
/** "20.-" and "20,--" have no decimals. */
const NO_DECIMALS = "[.,][-–—]{1,2}";
const NUMBER = new RegExp(
  `^${WORDS}([-(]?)${WORDS}(${DIGITS})(${NO_DECIMALS})?${WORDS}([-)]?)${WORDS}$`,
  "u",
);
const LONGEST = 60;

/** "1.234,50 €" and "(1,234.50)" are 1234.50 and -1234.50. */
export function readNumber(typed: string, marks: Marks): NumberReading | null {
  const text = typed.trim().replaceAll("−", "-");
  const match = text.length > LONGEST ? null : NUMBER.exec(text);
  if (!match) return null;
  const [, before = "", digits = "", noDecimals, after = ""] = match;
  if (!["", "-", "()"].includes(before + after)) return null;
  const sign = before + after && "-";
  const read = noDecimals ? integer(digits) : plain(digits, marks);
  if (!read) return null;
  return "number" in read
    ? { number: sign + read.number }
    : { either: [sign + read.either[0], sign + read.either[1]] };
}

/** Decide which of the marks separates the decimals. */
function plain(text: string, marks: Marks): NumberReading | null {
  const at = Math.max(text.lastIndexOf("."), text.lastIndexOf(","));
  const mark = text[at] as "." | "," | undefined;
  const [whole, decimals] = [text.slice(0, at), text.slice(at + 1)];
  // A mark that comes twice can only group thousands.
  if (!mark || whole.includes(mark)) return integer(text);
  if (/\D/.test(decimals)) return null;
  if (decimals.length === 3 && /^[1-9]\d{0,2}$/.test(whole)) {
    const either: [string, string] = [whole + decimals, tidy(whole, decimals)];
    if (marks[mark] === "unclear") return { either };
    return { number: either[marks[mark] === "thousands" ? 0 : 1] };
  }
  const read = integer(whole || "0");
  return read && { number: tidy(read.number, decimals) };
}

/** Digits in groups of three, or of two as in 12,34,567, all of them set apart in the same way. */
function integer(text: string): { number: string } | null {
  const [first = "", ...groups] = text.replaceAll(/[’ \u00a0\u202f]/g, "'").split(/[.,']/);
  const marks = new Set(text.replaceAll(/\d/g, "").replaceAll(/[’ \u00a0\u202f]/g, "'"));
  const final = groups.at(-1);
  const grouped =
    marks.size === 1 &&
    /^\d{1,3}$/.test(first) &&
    final?.length === 3 &&
    groups.every((group) => group.length === 3 || group.length === 2);
  return marks.size === 0 || grouped ? { number: tidy(first + groups.join(""), "") } : null;
}

function tidy(whole: string, decimals: string): string {
  const digits = whole.replace(/^0+(?=\d)/, "") || "0";
  return decimals ? `${digits}.${decimals}` : digits;
}

/** Reads the usual ways to write a date. Two answers mean that it is not clear which is meant. */
export function readDate(typed: string): DateReading | null {
  const text = typed.trim().toLowerCase();
  const parts = text.split(/[\s./,-]+/).filter(Boolean);
  if (parts.length !== 3) return null;
  const [a = "", b = "", c = ""] = parts;

  if (/^\d{4}$/.test(a)) return single(a, b, c);
  if (MONTHS.has(b)) return single(c, String(MONTHS.get(b)), a);
  if (MONTHS.has(a)) return single(c, String(MONTHS.get(a)), b);

  const dayFirst = valid(c, b, a);
  if (text.includes(".")) return dayFirst ? { date: dayFirst } : null;
  const monthFirst = valid(c, a, b);
  if (dayFirst && monthFirst && dayFirst !== monthFirst) return { either: [dayFirst, monthFirst] };
  const date = dayFirst ?? monthFirst;
  return date ? { date } : null;
}

function single(year: string, month: string, day: string): DateReading | null {
  const date = valid(year, month, day);
  return date ? { date } : null;
}

function valid(year: string, month: string, day: string): string | null {
  if (!/^(\d{2}|\d{4})$/.test(year) || !/^\d{1,2}$/.test(month) || !/^\d{1,2}$/.test(day)) {
    return null;
  }
  const full = year.length === 2 ? 2000 + Number(year) : Number(year);
  const date = new Date(Date.UTC(full, Number(month) - 1, Number(day)));
  const same = date.getUTCMonth() === Number(month) - 1 && date.getUTCDate() === Number(day);
  return same ? date.toISOString().slice(0, 10) : null;
}
