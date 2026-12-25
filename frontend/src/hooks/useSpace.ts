import { createContext, useContext } from "react";
import type { Space } from "../types";

export interface SpaceState {
  spaces: Space[];
  active: string | null; // null = All spaces
  setActive: (id: string | null) => void;
  refresh: () => Promise<void>; // never fails: the spaces already known stay
}

// Outside a SpaceProvider there are no spaces, and everything is shown
export const SpaceContext = createContext<SpaceState>({
  spaces: [], active: null, setActive: () => undefined, refresh: async () => undefined,
});

export const useSpace = () => useContext(SpaceContext);
