import { createContext } from "react";

// False in the current REST Preview; the prepared recovery boundary supplies
// true while work access is blocked. No authority or hardware commands here.
export const WorkInputBlocked = createContext(false);
