import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (name: string) => readFileSync(new URL(name, import.meta.url), "utf8");
const css = read("./globals.css");
const colours = new Map(
  [...css.matchAll(/--color-([\w-]+):\s*oklch\(([\d.]+) ([\d.]+) ([\d.]+)\)/g)].map((match) => [
    match[1] as string,
    linear(Number(match[2]), Number(match[3]), Number(match[4])),
  ]),
);

/** OKLCH to linear sRGB. */
function linear(l: number, c: number, h: number): [number, number, number] {
  const [a, b] = [c * Math.cos((h * Math.PI) / 180), c * Math.sin((h * Math.PI) / 180)];
  const long = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const medium = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const short = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    4.0767416621 * long - 3.3077115913 * medium + 0.2309699292 * short,
    -1.2684380046 * long + 2.6097574011 * medium - 0.3413193965 * short,
    -0.0041960863 * long - 0.7034186147 * medium + 1.707614701 * short,
  ];
}

function luminance(name: string): number {
  const colour = colours.get(name);
  if (!colour) throw new Error(`There is no colour called ${name}.`);
  const [r, g, b] = colour.map((part) => Math.min(1, Math.max(0, part))) as [
    number,
    number,
    number,
  ];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** As it has to be written where the style sheet doesn't reach. */
function hex(name: string): string {
  const parts = colours.get(name)?.map((part) => {
    const light = Math.min(1, Math.max(0, part));
    const shown = light <= 0.0031308 ? 12.92 * light : 1.055 * light ** (1 / 2.4) - 0.055;
    return Math.round(shown * 255)
      .toString(16)
      .padStart(2, "0");
  });
  return `#${parts?.join("")}`;
}

function contrast(a: string, b: string): number {
  const [dark, light] = [luminance(a), luminance(b)].sort((x, y) => x - y) as [number, number];
  return (light + 0.05) / (dark + 0.05);
}

describe("the inks", () => {
  it.each([...colours.keys()])("%s can be shown on any screen", (name) => {
    for (const part of colours.get(name) ?? []) {
      expect(part).toBeGreaterThan(-0.002);
      expect(part).toBeLessThan(1.002);
    }
  });

  it.each([
    ["print", ["paper", "wash", "ground", "marker", "pen-wash", "wrong-wash", "selection"], 7],
    ["ink-strong", ["paper", "wash", "ground", "rail", "rail-strong"], 7],
    ["ink", ["paper", "wash", "ground", "rail"], 4.5],
    ["pen", ["paper", "wash", "ground", "pen-wash"], 4.5],
    ["wrong", ["paper", "wash", "ground", "rail", "wrong-wash"], 4.5],
    ["paper", ["press", "press-strong", "wrong"], 4.5],
  ])("%s is easy to read on %s", (text, grounds, least) => {
    for (const ground of grounds) {
      expect(contrast(text, ground), `${text} on ${ground}`).toBeGreaterThanOrEqual(least);
    }
  });

  it.each([
    ["rule-strong", ["paper", "ground"]],
    ["marker-rule", ["paper"]],
    ["press", ["ground", "rail"]],
  ])("%s stands out as the edge of a control on %s", (edge, grounds) => {
    for (const ground of grounds) {
      expect(contrast(edge, ground), `${edge} on ${ground}`).toBeGreaterThanOrEqual(3);
    }
  });

  it("are the same around the page: in the bar of the browser", () => {
    const [, colour] = /themeColor: "(#\w{6})"/.exec(read("./layout.tsx")) ?? [];
    expect(colour).toBe(hex("rail"));
  });

  it("are the same around the page: in the icon of the tab", () => {
    const strokes = [...read("./icon.svg").matchAll(/stroke="(#\w{6})"/g)].map(([, ink]) => ink);
    expect([...new Set(strokes)]).toEqual([hex("ink-strong"), hex("marker"), hex("pen")]);
  });
});
