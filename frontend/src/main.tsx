import "@fontsource-variable/inter";
import "./styles/tokens.css";
import "./styles/base.css";
import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";

const Screen = /^\/landing\/?$/.test(window.location.pathname)
  ? lazy(() => import("./landing/Landing"))
  : lazy(() => import("./Studio"));

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Suspense fallback={null}><Screen /></Suspense>
  </StrictMode>,
);
