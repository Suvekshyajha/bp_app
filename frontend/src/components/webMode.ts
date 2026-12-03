import type { ChatRequest, WebMode } from "../types";

export type WebChoice = WebMode | "off";

// The only place a request gets its web setting: "off" sends nothing at all
export function webModeToSend(choice: WebChoice): Pick<ChatRequest, "web_mode"> {
  return choice === "off" ? {} : { web_mode: choice };
}
