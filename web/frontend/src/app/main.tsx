import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { StartupScreen } from "../screens/startup/StartupScreen";
import "../styles/startup.css";

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");
createRoot(root).render(<StrictMode><StartupScreen /></StrictMode>);
