import { afterEach, expect, it, vi } from "vitest";
import { burst } from "./sparks";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
  delete (Element.prototype as Partial<Element>).animate;
});

const still = (matches: boolean) => vi.stubGlobal("matchMedia", () => ({ matches }));

it("shows a burst that is hidden from screen readers and removes itself", () => {
  vi.useFakeTimers();
  still(false);
  Element.prototype.animate = vi.fn();
  burst();

  expect(document.querySelector(".sparks")?.getAttribute("aria-hidden")).toBe("true");
  vi.advanceTimersByTime(1000);
  expect(document.querySelector(".sparks")).toBeNull();
});

it("shows nothing to someone who wants less motion, or in a browser that cannot", () => {
  still(false);
  burst();
  still(true);
  Element.prototype.animate = vi.fn();
  burst();

  expect(document.querySelector(".sparks")).toBeNull();
});
