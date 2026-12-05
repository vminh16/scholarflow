import { useCallback, useEffect, useState } from "react";
import { deleteAnnotation, getAnnotations, putAnnotation } from "../api/client";
import type { Annotation } from "../api/types";

/** Highlights and notes of the open book. Optimistic: the UI updates first, a failed save rolls back. */
export function useAnnotations(onError: (msg: string) => void) {
  const [items, setItems] = useState<Record<string, Annotation>>({});

  useEffect(() => {
    getAnnotations()
      .then((list) => setItems(Object.fromEntries(list.map((a) => [a.id, a]))))
      .catch((e) => onError(`Không tải được chú thích: ${e.message}`));
  }, [onError]);

  const save = useCallback(
    (a: Annotation) => {
      let before: Annotation | undefined;
      setItems((m) => ((before = m[a.id]), { ...m, [a.id]: a }));
      putAnnotation(a)
        .then((saved) => setItems((m) => (m[a.id] ? { ...m, [a.id]: saved } : m)))
        .catch((e) => {
          setItems((m) => {
            const { [a.id]: _, ...rest } = m;
            return before ? { ...rest, [a.id]: before } : rest;
          });
          onError(`Không lưu được chú thích: ${e.message}`);
        });
    },
    [onError],
  );

  const remove = useCallback(
    (id: string) => {
      let before: Annotation | undefined;
      setItems((m) => {
        const { [id]: gone, ...rest } = m;
        before = gone;
        return rest;
      });
      deleteAnnotation(id).catch((e) => {
        if (before) setItems((m) => ({ ...m, [id]: before! }));
        onError(`Không xóa được chú thích: ${e.message}`);
      });
    },
    [onError],
  );

  return { items, save, remove };
}
