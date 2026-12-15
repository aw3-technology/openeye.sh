import { createRoot } from "react-dom/client";
import { HelmetProvider } from "react-helmet-async";
import App from "./App.tsx";
import "./index.css";
import { installTranslateDomGuard } from "./lib/translate-dom-guard";
import { captureReferralFromUrl } from "./lib/referral";

installTranslateDomGuard();
captureReferralFromUrl();

createRoot(document.getElementById("root")!).render(
  <HelmetProvider>
    <App />
  </HelmetProvider>
);
