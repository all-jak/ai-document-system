import { afterEach, beforeEach, vi } from "vitest";

/**
 * The clock that tells whether a press comes too soon. It stands still, except that a second
 * passes before each press, as if people took their time. A test about somebody who doesn't sets
 * `hurried` and moves the clock itself.
 */
export const clock = { now: 0, hurried: false };

beforeEach(() => {
  clock.hurried = false;
  vi.spyOn(performance, "now").mockImplementation(() => clock.now);
});
afterEach(() => vi.mocked(performance.now).mockRestore());

for (const press of ["pointerdown", "keydown"]) {
  window.addEventListener(press, () => (clock.now += clock.hurried ? 0 : 1000), true);
}
