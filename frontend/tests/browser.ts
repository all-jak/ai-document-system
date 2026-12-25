import { beforeEach, vi } from "vitest";

/** jsdom can't load another page. This notes where the browser would have gone. */
export const browser = { assign: vi.fn(), reload: vi.fn() };

beforeEach(() => {
  browser.assign.mockClear();
  browser.reload.mockClear();
  const real = window.location;
  // Not a proxy of the real one, whose own "assign" can't be replaced.
  const watched = new Proxy({} as Location, {
    get: (_, name) => {
      if (name === "assign" || name === "reload") return browser[name];
      const value = Reflect.get(real, name);
      return typeof value === "function" ? value.bind(real) : value;
    },
  });
  // The stand-in for the API takes it away again after the test.
  vi.stubGlobal("location", watched);
});

/** Whether the browser asks before it closes the page. */
export function asksBeforeClosing(): boolean {
  return !window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
}
