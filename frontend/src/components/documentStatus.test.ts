import { describe, expect, it } from "vitest";
import { describeProgress } from "./documentStatus";

describe("describeProgress", () => {
  it("moves forward with each stage the worker reports", () => {
    const order = ["parsing", "analyzing", "chunking", "embedding", "storing"];
    const percents = order.map((stage) => describeProgress("processing", stage).percent);

    expect(percents).toEqual([...percents].sort((a, b) => a - b));
    expect(new Set(percents).size).toBe(order.length);
    expect(Math.max(...percents)).toBeLessThan(100);
  });

  it("says a document is waiting when no stage is known yet", () => {
    expect(describeProgress("pending").label).toBe("Waiting in the queue");
    expect(describeProgress("pending", null).percent).toBeLessThan(10);
  });

  it("falls back to plain processing for an unknown stage", () => {
    expect(describeProgress("processing", "something_new").label).toBe("Processing");
  });
});
