import "@fontsource-variable/public-sans/wght.css";
import "@fontsource/chivo-mono/400.css";
import "@fontsource/chivo-mono/500.css";
import "./app.css";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Outlet, Route, Routes } from "react-router-dom";
import { RequiereAdmin } from "./components/Admin";
import { Marco } from "./components/Marco";
import { ProveedorPreferencias } from "./lib/preferencias";
import { Caso } from "./pages/Caso";
import { Casos } from "./pages/Casos";
import { Guia } from "./pages/Guia";
import { Inicio } from "./pages/Inicio";
import { Revisados } from "./pages/Revisados";
import { Simulador } from "./pages/cliente/Simulador";
import { Cuentas } from "./pages/admin/Cuentas";
import { Cumplimiento } from "./pages/admin/Cumplimiento";
import { Equipo } from "./pages/admin/Equipo";
import { Expediente } from "./pages/admin/Expediente";
import { Habeas } from "./pages/admin/Habeas";
import { Lista } from "./pages/admin/Lista";
import { Modelo } from "./pages/admin/Modelo";
import { Operacion } from "./pages/admin/Operacion";
import { Reglas } from "./pages/admin/Reglas";
import { ResumenAdmin } from "./pages/admin/Resumen";

const consultas = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } });

createRoot(document.getElementById("raiz")!).render(
  <StrictMode>
    <QueryClientProvider client={consultas}>
      <ProveedorPreferencias>
        <BrowserRouter basename="/app">
          <Routes>
            {/* El simulador del cliente lleva su propio marco: la app de Yuma Pay dentro de un celular */}
            <Route path="/cliente" element={<Simulador />} />
            <Route element={<Marco><Outlet /></Marco>}>
              <Route path="/" element={<Inicio />} />
              <Route path="/casos" element={<Casos />} />
              <Route path="/casos/:id" element={<Caso />} />
              <Route path="/revisados" element={<Revisados />} />
              <Route path="/guia" element={<Guia />} />
              <Route path="/admin" element={<RequiereAdmin><ResumenAdmin /></RequiereAdmin>} />
              <Route path="/admin/reglas" element={<RequiereAdmin><Reglas /></RequiereAdmin>} />
              <Route path="/admin/lista" element={<RequiereAdmin><Lista /></RequiereAdmin>} />
              <Route path="/admin/equipo" element={<RequiereAdmin><Equipo /></RequiereAdmin>} />
              <Route path="/admin/modelo" element={<RequiereAdmin><Modelo /></RequiereAdmin>} />
              <Route path="/admin/operacion" element={<RequiereAdmin><Operacion /></RequiereAdmin>} />
              <Route path="/admin/cumplimiento" element={<RequiereAdmin><Cumplimiento /></RequiereAdmin>} />
              <Route path="/admin/expediente/:id" element={<RequiereAdmin><Expediente /></RequiereAdmin>} />
              <Route path="/admin/habeas/:cliente" element={<RequiereAdmin><Habeas /></RequiereAdmin>} />
              <Route path="/admin/cuentas" element={<RequiereAdmin><Cuentas /></RequiereAdmin>} />
              <Route path="/admin/*" element={<RequiereAdmin><ResumenAdmin /></RequiereAdmin>} />
              <Route path="*" element={<Inicio />} />
            </Route>
          </Routes>
        </BrowserRouter>
      </ProveedorPreferencias>
    </QueryClientProvider>
  </StrictMode>,
);
