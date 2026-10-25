import "./styles/base.css"; // first: components' own styles build on it

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import { AccountProvider } from "./account";
import App from "./App";
import ErrorBoundary from "./components/ErrorBoundary";
import { clearDrafts } from "./lib/drafts";
import { installErrorReporting } from "./lib/errorReport";
import { initTheme } from "./theme";

installErrorReporting(); // first, so even setting up the page is covered (TECH_SPEC D87)
initTheme();
clearDrafts({ expiredOnly: true }); // drafts past their few days, even for boxes not opened

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ErrorBoundary>
      <BrowserRouter>
        <AccountProvider>
          <App />
        </AccountProvider>
      </BrowserRouter>
    </ErrorBoundary>
  </StrictMode>,
);
