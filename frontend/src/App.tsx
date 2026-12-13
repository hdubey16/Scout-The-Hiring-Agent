import { Route, Routes } from "react-router-dom";
import { Header } from "./components/Header";
import { EmptyState } from "./components/States";
import { Home } from "./pages/Home";
import { RunPage } from "./pages/Run";

export default function App() {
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
          <Route path="/scout/:threadId" element={<RunPage />} />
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
    </>
  );
}
