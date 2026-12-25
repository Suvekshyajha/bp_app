import { afterEach, expect, it, vi } from "vitest";
import { deleteRecord, setRecordDone } from "../api";
import { onTrackerChange } from "./trackerChanges";

afterEach(() => vi.unstubAllGlobals());

const answer = (status: number) => vi.stubGlobal("fetch", vi.fn(async () => new Response(status === 204 ? null : "{}", { status })));

it("is told after a save in the Tracker, not after a refused one, and not once it stopped listening", async () => {
  const heard = vi.fn();
  const stop = onTrackerChange(heard);

  answer(204);
  await deleteRecord("r1");
  expect(heard).toHaveBeenCalledTimes(1);

  answer(500);
  await expect(setRecordDone("r1", true)).rejects.toThrow();
  expect(heard).toHaveBeenCalledTimes(1);

  stop();
  answer(204);
  await deleteRecord("r2");
  expect(heard).toHaveBeenCalledTimes(1);
});
