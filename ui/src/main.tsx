import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./index.css";

document.documentElement.classList.toggle("dark", localStorage.getItem("settinger-theme") !== "light");
createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
