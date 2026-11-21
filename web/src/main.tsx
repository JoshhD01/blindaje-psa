import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "./app.css";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Marco } from "./components/Marco";
import { ProveedorPreferencias } from "./lib/preferencias";
import { Caso } from "./pages/Caso";
import { Casos } from "./pages/Casos";
import { Guia } from "./pages/Guia";
import { Inicio } from "./pages/Inicio";
import { Revisados } from "./pages/Revisados";

const consultas = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

createRoot(document.getElementById("raiz")!).render(
  <StrictMode>
    <QueryClientProvider client={consultas}>
      <ProveedorPreferencias>
        <BrowserRouter basename="/app">
          <Marco>
            <Routes>
              <Route path="/" element={<Inicio />} />
              <Route path="/casos" element={<Casos />} />
              <Route path="/casos/:id" element={<Caso />} />
              <Route path="/revisados" element={<Revisados />} />
              <Route path="/guia" element={<Guia />} />
              <Route path="*" element={<Inicio />} />
            </Routes>
          </Marco>
        </BrowserRouter>
      </ProveedorPreferencias>
    </QueryClientProvider>
  </StrictMode>,
);
