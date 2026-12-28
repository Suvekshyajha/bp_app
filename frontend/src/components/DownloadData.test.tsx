import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import * as api from "../api";
import { downloadZip } from "../services/journalExport";
import { DownloadData } from "./DownloadData";

vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), downloadMyData: vi.fn() }));
vi.mock("../services/journalExport", () => ({ downloadZip: vi.fn() }));

const box = () => screen.getByLabelText("Your password") as HTMLInputElement;
const button = () => screen.getByRole("button") as HTMLButtonElement;

beforeEach(() => {
  vi.mocked(api.downloadMyData).mockReset();
  vi.mocked(downloadZip).mockReset();
});
afterEach(cleanup);

it("saves the file after the password, once, and forgets the password", async () => {
  const file = new Blob(["zip"]);
  vi.mocked(api.downloadMyData).mockResolvedValue(file);
  render(<DownloadData onLogout={vi.fn()} />);
  expect(button().disabled).toBe(true);

  fireEvent.change(box(), { target: { value: "secret" } });
  fireEvent.submit(box().form!);
  fireEvent.submit(box().form!);

  await screen.findByRole("status");
  expect(api.downloadMyData).toHaveBeenCalledExactlyOnceWith("secret");
  expect(vi.mocked(downloadZip).mock.calls[0][0]).toMatch(/^infomate-data-\d{4}-\d\d-\d\d\.zip$/);
  expect(vi.mocked(downloadZip).mock.calls[0][1]).toBe(file);
  expect(box().value).toBe("");
});

it("shows what the server said, and saves nothing", async () => {
  vi.mocked(api.downloadMyData).mockRejectedValue(new Error("Your password is not right."));
  render(<DownloadData onLogout={vi.fn()} />);
  fireEvent.change(box(), { target: { value: "wrong" } });
  fireEvent.submit(box().form!);

  expect((await screen.findByRole("alert")).textContent).toBe("Your password is not right.");
  expect(downloadZip).not.toHaveBeenCalled();
  expect(box().value).toBe("wrong");
});

it("goes to the login when the session is over", async () => {
  vi.mocked(api.downloadMyData).mockRejectedValue(new api.UnauthorizedError());
  const onLogout = vi.fn();
  render(<DownloadData onLogout={onLogout} />);
  fireEvent.change(box(), { target: { value: "x" } });
  fireEvent.submit(box().form!);

  await waitFor(() => expect(onLogout).toHaveBeenCalled());
});
