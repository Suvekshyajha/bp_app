import type { MouseEvent } from "react";
import { Link } from "react-router-dom";
import type { PageLink } from "./pageLinks";

// A group of links to pages, the same in every sidebar
export function SideLinks({ links, current, disabled = false, onFollow }: {
  links: PageLink[];
  current: string;
  disabled?: boolean; // an answer is being written: leaving now would cut it off
  onFollow?: (event: MouseEvent, id: string) => void;
}) {
  return links.map((link) =>
    disabled && link.id !== current ? (
      <button key={link.id} type="button" className="workspace-link" disabled title="Wait for the answer to finish">
        {link.icon} <span>{link.label}</span>
      </button>
    ) : (
      <Link
        key={link.id}
        to={link.to}
        className={"workspace-link" + (link.id === current ? " is-active" : "")}
        aria-current={link.id === current ? "page" : undefined}
        onClick={(event) => onFollow?.(event, link.id)}
      >
        {link.icon} <span>{link.label}</span>
      </Link>
    ),
  );
}
