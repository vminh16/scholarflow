import { useEffect, useReducer } from "react";
import { getTranslations, openEvents } from "../api/client";
import type { ServerEvent, Translation } from "../api/types";

type LiveTranslation = Translation & { incompleteStream?: true };
export type Translations = Record<string, LiveTranslation>;
type State = { t: Translations; fresh: Set<string>; epoch: number; ready: boolean }; // fresh: ids with events since (re)connect
type Action = ServerEvent | { type: "open" } | { type: "snapshot"; items: Translation[] };

function apply(t: Translations, e: ServerEvent, seen: boolean): Translations {
  switch (e.type) {
    case "status": {
      const next = { ...t };
      if (e.status === "pending") delete next[e.id]; // requeued: ignore the stale run's deltas
      else next[e.id] = { id: e.id, text: "", status: e.status, issues: [] };
      return next;
    }
    case "delta": {
      // A delta after (re)connecting can be the middle of a stream. Mark it running and wait for complete text.
      if (!seen) return { ...t, [e.id]: { id: e.id, text: "", status: "running", issues: [], incompleteStream: true } };
      const cur = t[e.id];
      if (cur?.status !== "running" || cur.incompleteStream) return t;
      return { ...t, [e.id]: { ...cur, text: cur.text + e.d } };
    }
    case "reset": // QA failed, the model tries again
      if (seen && t[e.id]?.status !== "running") return t;
      return { ...t, [e.id]: { id: e.id, text: "", status: "running", issues: [] } };
    case "done": {
      const { type: _type, ...done } = e;
      return { ...t, [e.id]: done };
    }
  }
}

function reducer(s: State, a: Action): State {
  if (a.type === "open") return { ...s, fresh: new Set(), epoch: s.epoch + 1 };
  if (a.type === "snapshot") {
    // the snapshot is the truth, except for blocks whose events arrived after the connection
    const t: Translations = {};
    for (const item of a.items) t[item.id] = item;
    for (const id of s.fresh) {
      if (s.t[id]) t[id] = s.t[id];
      else delete t[id];
    }
    return { ...s, t, ready: true };
  }
  return { ...s, t: apply(s.t, a, s.fresh.has(a.id)), fresh: new Set(s.fresh).add(a.id) };
}

/** Live translations: SSE first, then the snapshot, so no event falls in between. */
export function useTranslations() {
  const [state, dispatch] = useReducer(reducer, { t: {}, fresh: new Set<string>(), epoch: 0, ready: false });
  useEffect(() => {
    let retry = 0;
    let request: AbortController | undefined;
    const sync = () => {
      clearTimeout(retry);
      request?.abort();
      request = new AbortController();
      const { signal } = request;
      dispatch({ type: "open" });
      const fetchSnapshot = () => {
        getTranslations(signal)
          .then((items) => {
            if (!signal.aborted) dispatch({ type: "snapshot", items });
          })
          .catch(() => {
            if (!signal.aborted) retry = window.setTimeout(fetchSnapshot, 2000);
          });
      };
      fetchSnapshot();
    };
    const close = openEvents(dispatch, sync);
    return () => {
      clearTimeout(retry);
      request?.abort();
      close();
    };
  }, []);
  return [state.t, state.epoch, state.ready] as const;
}
