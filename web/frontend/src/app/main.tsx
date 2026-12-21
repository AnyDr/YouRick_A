import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { StartupScreen } from "../screens/startup/StartupScreen";
import { ComputingScreen } from "../screens/system_status/ComputingScreen";
import "../styles/startup.css";
import "../styles/system-status.css";

function App() {
  const [computing, setComputing] = useState(false);
  return computing ? <ComputingScreen onBack={() => setComputing(false)}/> : <StartupScreen onComputing={() => setComputing(true)}/>;
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing application root");
createRoot(root).render(<StrictMode><App /></StrictMode>);
