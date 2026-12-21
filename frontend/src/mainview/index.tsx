import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createHashRouter, RouterProvider } from "react-router-dom";
import { App } from "./components/app";
import { LogsPage } from "./components/LogsPage";
import { PresetEditPage } from "./components/PresetEditPage";
import { PresetList } from "./components/PresetList";
import { SettingsPage } from "./components/SettingsPage";
import { VoicesPage } from "./components/VoicesPage";
import "./index.css";
import i18next from "i18next";
import { I18nextProvider } from "react-i18next";
import { RequireDebug } from "./guards/RequireDebug";
import { initializeRendererI18n } from "./lib/i18n";

const router = createHashRouter([
  {
    path: "/",
    element: <App />,
    children: [
      { index: true, element: <PresetList /> },
      { path: "preset/:id", element: <PresetEditPage /> },
      { path: "voices", element: <VoicesPage /> },
      { path: "settings", element: <SettingsPage /> },
      {
        element: <RequireDebug />,
        children: [{ path: "logs", element: <LogsPage /> }],
      },
    ],
  },
]);

const rootElement = document.getElementById("root");
if (!rootElement) throw new Error("Root element not found");

initializeRendererI18n()
  .then(() => {
    createRoot(rootElement).render(
      <StrictMode>
        <I18nextProvider i18n={i18next}>
          <RouterProvider router={router} />
        </I18nextProvider>
      </StrictMode>,
    );
  })
  .catch((error) => {
    console.error("Failed to initialize localization:", error);
  });
