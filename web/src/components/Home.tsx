import { useState } from "react";
import { type DesktopState, openBook, pickPdf, startEngine } from "../api/desktop";

const mb = (bytes: number) => `${Math.round(bytes / 2 ** 20)} MB`;

/** Desktop home: first-run setup (GPU consent, model download, engine start), then the book list. */
export default function Home({ state, onChange }: { state: DesktopState; onChange: (s: DesktopState) => void }) {
  const [error, setError] = useState("");
  const [typedPath, setTypedPath] = useState("");
  const act = (p: Promise<DesktopState>) => p.then(onChange, (e: Error) => setError(e.message));

  async function choosePdf() {
    setError("");
    const picked = await pickPdf().catch((e: Error) => (setError(e.message), null));
    if (picked === undefined) setTypedPath((p) => p || " "); // plain browser: show the path field
    else if (picked) act(openBook(picked));
  }

  const { phase } = state;
  return (
    <main className="home">
      <h1 className="home-title">
        <img src="/favicon.svg" width="44" height="44" alt="" />
        ScholarFlow
      </h1>
      <p className="home-sub">Đọc sách kỹ thuật tiếng Anh, dịch sang tiếng Việt ngay trên máy, không cần mạng.</p>

      {phase === "setup" && (
        <section className="home-card">
          <h2>Cài đặt lần đầu</h2>
          <p>
            {state.model.present ? (
              <>Mô hình dịch <b>{state.model.label}</b> đã có sẵn trên máy.</>
            ) : (
              <>
                ScholarFlow cần tải mô hình dịch <b>{state.model.label}</b> ({mb(state.model.size)}) một lần. Sau đó app
                dùng được hoàn toàn offline.
              </>
            )}
          </p>
          <p>
            Cho phép kiểm tra card đồ họa (GPU)? Nếu máy có GPU đủ bộ nhớ, bản dịch sẽ nhanh hơn. Không có GPU thì
            app dùng CPU.
          </p>
          <div className="home-actions">
            <button type="button" className="primary" onClick={() => act(startEngine(true))}>
              Kiểm tra GPU và bắt đầu
            </button>
            <button type="button" onClick={() => act(startEngine(false))}>Chỉ dùng CPU</button>
          </div>
        </section>
      )}

      {phase === "downloading" && (
        <section className="home-card" role="status">
          <h2>Đang tải mô hình dịch</h2>
          <progress max={state.progress?.[1] ?? state.model.size} value={state.progress?.[0] ?? 0} />
          <p className="muted">
            {state.progress ? `${mb(state.progress[0])} / ${mb(state.progress[1])}` : "Đang kết nối…"} · mất mạng thì
            lần mở sau sẽ tải tiếp, không phải tải lại từ đầu.
          </p>
        </section>
      )}

      {phase === "starting" && (
        <section className="home-card" role="status">
          <h2>Đang khởi động bộ dịch…</h2>
          <p className="muted">Thường mất vài giây.</p>
        </section>
      )}

      {phase === "error" && (
        <section className="home-card error" role="alert">
          <h2>Không khởi động được bộ dịch</h2>
          <pre>{state.message}</pre>
          <button type="button" className="primary" onClick={() => act(startEngine(null))}>Thử lại</button>
        </section>
      )}

      {(phase === "ready" || phase === "opening") && (
        <section className="home-card">
          <div className="home-actions">
            <button type="button" className="primary" disabled={phase === "opening"} onClick={choosePdf}>
              Mở file PDF…
            </button>
            <span className="muted">
              Bộ dịch chạy trên {state.device === "cpu" ? "CPU" : (state.gpus.find((g) => g.id === state.device)?.name ?? "GPU")}
            </span>
            <button type="button" disabled={phase === "opening"} onClick={() => act(startEngine(state.device === "cpu"))}>
              {state.device === "cpu" ? "Dùng GPU" : "Chuyển sang CPU"}
            </button>
          </div>
          {typedPath && (
            <form className="home-path" onSubmit={(e) => (e.preventDefault(), act(openBook(typedPath.trim())))}>
              <input autoFocus value={typedPath.trim()} placeholder="/đường/dẫn/tới/sách.pdf" aria-label="Đường dẫn file PDF"
                onChange={(e) => setTypedPath(e.target.value || " ")} />
              <button type="submit">Mở</button>
            </form>
          )}
          {phase === "opening" && (
            <p role="status">Đang phân tích <b>{state.message}</b>… sách dày có thể mất khoảng 30 giây ở lần mở đầu tiên.</p>
          )}
          {phase === "ready" && state.message && <p className="error" role="alert">{state.message}</p>}
          {state.recent.length > 0 && (
            <>
              <h2>Đọc gần đây</h2>
              <ul className="recent">
                {state.recent.map((r) => (
                  <li key={r.path}>
                    <button type="button" disabled={phase === "opening"} onClick={() => act(openBook(r.path))} title={r.path}>
                      <span>{r.title}</span>
                      <small className="muted">{r.path}</small>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </main>
  );
}
