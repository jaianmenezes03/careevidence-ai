import "./styles/index.css";

import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { createQueryClient } from "./api/queries";
import { App } from "./app/App";

const container = document.getElementById("root");
if (!container) {
  throw new Error("Missing #root element");
}

// Vite replaces MODE at build time, so the live build drops this import entirely.
if (import.meta.env.MODE === "fixture") {
  const { startFixtures } = await import("./fixtures/start");
  await startFixtures();
}

createRoot(container).render(
  <StrictMode>
    <QueryClientProvider client={createQueryClient()}>
      <App fixture={import.meta.env.MODE === "fixture"} />
    </QueryClientProvider>
  </StrictMode>,
);
