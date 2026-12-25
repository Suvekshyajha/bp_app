import { expect, it } from "vitest";
import { greetingFor, hueOf } from "./personal";

const at = (hour: number) => new Date(2026, 11, 25, hour, 30);

it("greets by the hour and the first name", () => {
  expect([4, 5, 12, 17, 22].map((hour) => greetingFor("asha rai", at(hour)))).toEqual([
    "Hello, Asha.", "Good morning, Asha.", "Good afternoon, Asha.", "Good evening, Asha.", "Hello, Asha.",
  ]);
  expect(greetingFor("  ", at(9))).toBe("Good morning.");
});

it("gives a name one colour, however it is typed", () => {
  expect(hueOf("Asha")).toBe(hueOf(" asha "));
  expect(hueOf("Asha")).not.toBe(hueOf("Bina"));
  for (const name of ["", "अनिता", "a".repeat(200)]) expect(hueOf(name)).toSatisfy((hue: number) => hue >= 0 && hue < 360);
});
