// Typed requests such as "forget this". Only a message that is nothing but the
// request counts, so a sentence that merely mentions forgetting is sent as usual.
const FORGET_COMMAND =
  /^(?:please\s+)?(?:forget|don['’]?t\s+remember|do\s+not\s+remember)\s+(?:(?:this|that)(?:\s+(?:msg|message))?|what\s+i\s+(?:just\s+)?said|(?:my|the)\s+last\s+(?:msg|message))(?:\s+please)?\s*[.!]*$/i;

export function isForgetCommand(text: string): boolean {
  return FORGET_COMMAND.test(text.trim());
}
