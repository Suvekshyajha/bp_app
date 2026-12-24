import { createContext, useContext } from "react";

export const ALREADY_SAVED = "You already have a flashcard with this question and answer.";

// What to do when the server says the login has ended. Given by the page, used by whatever calls the server.
export const SignedOutContext = createContext<() => void>(() => undefined);
export const useSignedOut = () => useContext(SignedOutContext);
