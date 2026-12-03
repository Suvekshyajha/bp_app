import { describe, expect, it } from "vitest";
import { LIMITS_TEXT } from "./documentLimits";

describe("the upload hint", () => {
  it("gives each file type its own limit", () => {
    expect(LIMITS_TEXT).toBe("PDF up to 10 MB · DOCX up to 5 MB · TXT and MD up to 2 MB · Pictures up to 5 MB");
  });
});
