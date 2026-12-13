import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router-dom";
import { Toaster } from "sonner";
import { Header } from "./components/Header";
import { EmptyState, RunSkeleton } from "./components/States";
import { Home } from "./pages/Home";
import { useTheme } from "./theme/ThemeProvider";

// The run/brief page carries React Flow + Recharts; load it only when needed
// so the home page stays light.
const RunPage = lazy(() => import("./pages/Run").then((m) => ({ default: m.RunPage })));

export default function App() {
  const { resolved } = useTheme();
  return (
    <>
      <div className="contour-bg" aria-hidden />
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-surface focus:px-3 focus:py-2"
      >
        Skip to content
      </a>
      <Header />
      <main id="main" className="relative z-[1]">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route
            path="/scout/:threadId"
            element={
              <Suspense
                fallback={
                  <div className="mx-auto max-w-7xl px-4 pt-20 sm:px-6">
                    <RunSkeleton />
                  </div>
                }
              >
                <RunPage />
              </Suspense>
            }
          />
          <Route
            path="*"
            element={
              <div className="px-4 py-16">
                <EmptyState title="Page not found">That route doesn't exist.</EmptyState>
              </div>
            }
          />
        </Routes>
      </main>
      <Toaster theme={resolved} position="bottom-right" className="toaster" />
    </>
  );
}
