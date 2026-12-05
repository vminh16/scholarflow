import { langName } from "../lang";
import { useEffect, useState } from "react";
import { getGlossary, putGlossary } from "../api/client";
import type { Policy, Term } from "../api/types";

const POLICIES: { value: Policy; label: string }[] = [
  { value: "TRANSLATE", label: "Dịch" },
  { value: "PARENTHETICAL", label: "Dịch, kèm gốc" },
  { value: "KEEP_EN", label: "Giữ tiếng Anh" },
];

export default function GlossaryPanel({ source, target, onClose }: { source: string; target: string; onClose: () => void }) {
  const [seed, setSeed] = useState<Term[]>([]);
  const [user, setUser] = useState<Term[]>([]);
  const [message, setMessage] = useState("");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  useEffect(() => {
    getGlossary()
      .then((g) => {
        setSeed(g.seed);
        setUser(g.user);
      })
      .catch((e) => setMessage(`Không tải được thuật ngữ: ${e.message}`));
  }, []);

  const update = (i: number, patch: Partial<Term>) => setUser((u) => u.map((t, j) => (j === i ? { ...t, ...patch } : t)));

  async function save() {
    const terms = user.filter((t) => t.source.trim());
    try {
      const { requeued } = await putGlossary(terms);
      setUser(terms);
      setMessage(requeued ? `Đã lưu. ${requeued} đoạn sẽ được dịch lại.` : "Đã lưu. Không đoạn nào bị ảnh hưởng.");
    } catch (e) {
      setMessage(`Chưa lưu được: ${(e as Error).message}`);
    }
  }

  return (
    <aside className="drawer" aria-label="Thuật ngữ">
      <header>
        <h2>Thuật ngữ</h2>
        <button type="button" onClick={onClose} aria-label="Đóng" autoFocus>
          ✕
        </button>
      </header>
      <p className="hint">Thuật ngữ của bạn được ưu tiên hơn danh sách có sẵn. Chỉ những đoạn chứa thuật ngữ thay đổi mới được dịch lại.</p>
      <table>
        <thead>
          <tr>
            <th scope="col">{langName(source)}</th>
            <th scope="col">{langName(target)}</th>
            <th scope="col">Cách dùng</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {user.map((t, i) => (
            <tr key={i}>
              <td>
                <input aria-label={langName(source)} value={t.source} onChange={(e) => update(i, { source: e.target.value })} />
              </td>
              <td>
                <input
                  aria-label={langName(target)}
                  value={t.target}
                  disabled={t.policy === "KEEP_EN"}
                  onChange={(e) => update(i, { target: e.target.value })}
                />
              </td>
              <td>
                <select aria-label="Cách dùng" value={t.policy} onChange={(e) => update(i, { policy: e.target.value as Policy })}>
                  {POLICIES.map((p) => (
                    <option key={p.value} value={p.value}>
                      {p.label}
                    </option>
                  ))}
                </select>
              </td>
              <td>
                <button type="button" aria-label={`Xoá ${t.source}`} onClick={() => setUser((u) => u.filter((_, j) => j !== i))}>
                  ✕
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="actions">
        <button type="button" onClick={() => setUser((u) => [...u, { source: "", target: "", policy: "TRANSLATE" }])}>
          Thêm thuật ngữ
        </button>
        <button type="button" className="primary" onClick={save}>
          Lưu và dịch lại
        </button>
      </div>
      {message && (
        <p className="message" role="status">
          {message}
        </p>
      )}
      <details>
        <summary>Danh sách có sẵn ({seed.length})</summary>
        <ul className="seed">
          {seed.map((t) => (
            <li key={t.source}>
              <span lang={source}>{t.source}</span> <span>{t.policy === "KEEP_EN" ? "giữ nguyên" : t.target}</span>
            </li>
          ))}
        </ul>
      </details>
    </aside>
  );
}
