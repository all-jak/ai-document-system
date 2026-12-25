import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";

/** What browsers have and jsdom doesn't. Nothing has a size there, so there is nothing to tell. */
class Unmeasured {
  observe() {}
  unobserve() {}
  disconnect() {}
}
Object.assign(window, {
  ResizeObserver: Unmeasured,
  matchMedia: (query: string) => ({ matches: query === "(pointer: fine)" }),
  scrollTo: () => {},
});
Element.prototype.scrollTo = function scrollTo(this: Element, to?: ScrollToOptions | number) {
  this.scrollTop = typeof to === "object" ? (to.top ?? 0) : 0;
  setTimeout(() => this.dispatchEvent(new Event("scroll")));
};

// Browsers take the focus from a button that is switched off, and don't give it back.
new MutationObserver((changes) => {
  for (const { target } of changes) {
    const isLost = target === document.activeElement && (target as Element).matches(":disabled");
    if (isLost) (target as HTMLElement).blur();
  }
}).observe(document, { subtree: true, attributeFilter: ["disabled"] });

beforeEach(() => history.replaceState(null, "", "/"));
afterEach(cleanup);
