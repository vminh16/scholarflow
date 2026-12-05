import { StrictMode, useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "katex/dist/katex.min.css";
import App from "./App";
import { closeBook, type DesktopState, getDesktopState } from "./api/desktop";
import Home from "./components/Home";
import "./styles.css";

const POLL_MS = 500;

/** Desktop mode shows Home until a book is open; `scholarflow open book.pdf` goes straight to the reader. */
function Root() {
  const [desktop, setDesktop] = useState<DesktopState | null | undefined>(undefined);
  const reading = desktop?.phase === "reading";

  useEffect(() => {
    if (reading || desktop === null) return; // the reader needs no polling; null = not desktop mode
    let alive = true;
    const tick = () =>
      getDesktopState().then(
        (s) => alive && setDesktop(s),
        () => {}, // backend restarting: try again on the next tick
      );
    tick();
    const t = setInterval(tick, POLL_MS);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [reading, desktop === null]); // eslint-disable-line react-hooks/exhaustive-deps

  const toLibrary = useCallback(() => closeBook().then(setDesktop), []);

  if (desktop === undefined) return null;
  if (desktop === null) return <App />;
  if (reading) return <App key={desktop.book ?? ""} onLibrary={toLibrary} />;
  return <Home state={desktop} onChange={setDesktop} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
