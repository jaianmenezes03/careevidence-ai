import "./styles/index.css";

import { QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter } from "react-router";
import { RouterProvider } from "react-router/dom";

import { createQueryClient } from "./api/queries";
import { createRoutes } from "./app/routes";

const container = document.getElementById("root");
if (!container) {
  throw new Error("Missing #root element");
}

// Vite replaces MODE at build time, so the live build drops this import entirely.
if (import.meta.env.MODE === "fixture") {
  const { startFixtures } = await import("./fixtures/start");
  await startFixtures();
}

const router = createBrowserRouter(createRoutes(import.meta.env.MODE === "fixture"));

createRoot(container).render(
  <StrictMode>
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
