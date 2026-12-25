export type Question = {
  title: string;
  text?: string;
  action: string; // the button that does it, named after what it does
  danger?: boolean; // something is deleted
};

type Asker = (question: Question) => Promise<boolean>;

let asker: Asker | null = null;

// The window on the page (components/ConfirmDialog.tsx) answers for as long as it is there
export function setAsker(next: Asker | null) {
  asker = next;
}

// "Are you sure?" True when the person chose the action. The browser's own box stands in when the app's window is
// not on the page, so nothing is ever deleted without a question.
export function ask(question: Question): Promise<boolean> {
  if (asker) return asker(question);

  return Promise.resolve(window.confirm(question.title + (question.text ? "\n\n" + question.text : "")));
}

// Goes on at once when nothing had to be asked, else after a yes
export function whenYes(answer: boolean | Promise<boolean>, go: () => void) {
  if (answer === true) go();
  else if (answer) void answer.then((yes) => yes && go());
}
