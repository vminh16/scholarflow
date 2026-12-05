/** Desktop mode (Tauri shell + `scholarflow desktop`): home screen state and actions. */

export type Phase = "setup" | "downloading" | "starting" | "ready" | "opening" | "reading" | "error";

export interface Gpu {
  id: string;
  name: string;
  total_mib: number;
  free_mib: number;
}

export interface RecentBook {
  path: string;
  title: string;
  opened: number;
}

export interface DesktopState {
  phase: Phase;
  message: string;
  progress: [number, number] | null;
  gpu_consent: boolean | null;
  gpus: Gpu[];
  device: string;
  model: { name: string; label: string; size: number; present: boolean };
  ram_mb: number;
  recent: RecentBook[];
  book: string | null;
}

async function call(method: string, path: string, body?: unknown): Promise<DesktopState> {
  const res = await fetch(`/api/desktop/${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const detail = await res.json().then((j) => j.detail, () => res.statusText);
    throw new Error(String(detail));
  }
  return res.json();
}

/** null: not desktop mode (`scholarflow open book.pdf` serves the reader only). */
export async function getDesktopState(): Promise<DesktopState | null> {
  const res = await fetch("/api/desktop/state");
  return res.status === 404 ? null : res.json();
}

export const startEngine = (allowGpu: boolean | null) => call("POST", "start", { allow_gpu: allowGpu });
export const openBook = (path: string) => call("POST", "open", { path });
export const closeBook = () => call("POST", "close");

interface TauriGlobal {
  core: { invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> };
}

/** Native file dialog in the Tauri window; null in a plain browser (the UI asks for a path). */
export async function pickPdf(): Promise<string | null | undefined> {
  const tauri = (window as unknown as { __TAURI__?: TauriGlobal }).__TAURI__;
  if (!tauri) return undefined;
  return tauri.core.invoke<string | null>("plugin:dialog|open", {
    options: { multiple: false, directory: false, filters: [{ name: "PDF", extensions: ["pdf"] }] },
  });
}
