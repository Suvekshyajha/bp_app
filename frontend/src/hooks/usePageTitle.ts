import { useEffect } from "react";

// "Journal · InfoMate" on the browser tab, so several open tabs can be told apart
export function usePageTitle(title: string): void {
  useEffect(() => {
    document.title = `${title} · InfoMate`;

    return () => {
      document.title = "InfoMate";
    };
  }, [title]);
}
