import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { LoginPage } from "./LoginPage";

afterEach(cleanup);

// The page opens on "sign up"; "Log in" switches it
const goToLogin = () => fireEvent.click(screen.getByRole("button", { name: "Log in" }));

describe("the login page note about a forgotten password", () => {
  it("is shown on the log in form, with what to do", () => {
    render(<LoginPage onAuthenticated={() => undefined} />);
    goToLogin();

    const note = screen.getByText(/Forgot your password\?/);
    expect(note.textContent).toMatch(/not available yet/);
    expect(note.textContent).toMatch(/Ask the person who runs this app/);
  });

  it("is not shown when creating an account", () => {
    render(<LoginPage onAuthenticated={() => undefined} />);

    expect(screen.queryByText(/Forgot your password\?/)).toBeNull();
  });
});
