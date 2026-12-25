/** Exact sums of amounts, which travel as text because a float can't hold every cent. */

type Scaled = { units: bigint; places: number };

const PLAIN = /^-?\d+(\.\d+)?$/;

export function isDecimal(text: string): boolean {
  return PLAIN.test(text);
}

export function add(...values: string[]): string {
  const numbers = values.map(parse);
  const places = Math.max(0, ...numbers.map((number) => number.places));
  return write({ units: numbers.reduce((sum, number) => sum + scale(number, places), 0n), places });
}

export function negate(value: string): string {
  const { units, places } = parse(value);
  return write({ units: -units, places });
}

export function subtract(from: string, value: string): string {
  return add(from, negate(value));
}

export function multiply(a: string, b: string): string {
  const [left, right] = [parse(a), parse(b)];
  return write({ units: left.units * right.units, places: left.places + right.places });
}

/** Whether both mean the same number, or both are empty. */
export function sameValue(a: string | null, b: string | null): boolean {
  if (a === null || b === null) return a === b;
  return subtract(a, b) === "0";
}

function parse(text: string): Scaled {
  if (!isDecimal(text)) throw new RangeError(`"${text}" is not a plain number.`);
  const [whole = "0", decimals = ""] = text.split(".");
  return { units: BigInt(whole + decimals), places: decimals.length };
}

function scale({ units, places }: Scaled, wanted: number): bigint {
  return units * 10n ** BigInt(wanted - places);
}

function write({ units, places }: Scaled): string {
  const digits = (units < 0n ? -units : units).toString().padStart(places + 1, "0");
  const whole = digits.slice(0, digits.length - places);
  const decimals = digits.slice(digits.length - places).replace(/0+$/, "");
  return (units < 0n ? "-" : "") + whole + (decimals && `.${decimals}`);
}
