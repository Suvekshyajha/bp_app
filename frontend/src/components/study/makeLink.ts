export const MAKE_HASH = "#make";

// Opens Study with a document ticked, at the place where flashcards are made. Nothing is made until the user
// presses the button there: it asks the model.
export const makeCardsLink = (documentId: string) =>
  "/study?" + new URLSearchParams({ docs: documentId }).toString() + MAKE_HASH;
