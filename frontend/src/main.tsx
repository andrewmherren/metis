import "./styles/base.css"; // first: components' own styles build on it

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";

import { AccountProvider } from "./account";
import App from "./App";
import { clearDrafts } from "./lib/drafts";
import { initTheme } from "./theme";

initTheme();
clearDrafts({ expiredOnly: true }); // drafts past their few days, even for boxes not opened

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <AccountProvider>
        <App />
      </AccountProvider>
    </BrowserRouter>
  </StrictMode>,
);
