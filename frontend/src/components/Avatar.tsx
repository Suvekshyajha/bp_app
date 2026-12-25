import type { CSSProperties } from "react";
import { hueOf } from "../services/personal";

// The first letter of the user's name, in a colour of their own
export function Avatar({ name }: { name: string }) {
  return (
    <div className="account-avatar is-own" style={{ "--hue": hueOf(name) } as CSSProperties} aria-hidden="true">
      {name.slice(0, 1).toUpperCase()}
    </div>
  );
}
