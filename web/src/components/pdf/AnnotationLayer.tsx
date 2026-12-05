import { useEffect, useRef, useState } from "react";
import { COLORS, type Annotation, type Block, type Color } from "../../api/types";
import type { Box, NRect } from "./coords";

const at = (box: Box, r: NRect) => ({
  left: box.left + r[0] * box.width,
  top: box.top + r[1] * box.height,
  width: (r[2] - r[0]) * box.width,
  height: (r[3] - r[1]) * box.height,
});

/** Highlights, note pins and the block being read, drawn over the pages (not into the canvas). */
export function AnnotationLayer({
  annotations,
  pageBox,
  active,
  onOpen,
}: {
  annotations: Annotation[];
  pageBox: (page: number) => Box | null;
  active: Block | undefined;
  onOpen(id: string): void;
}) {
  const activeBox = active && pageBox(active.page);
  return (
    <>
      {activeBox && <div className="highlight" style={at(activeBox, active.bbox)} />}
      {annotations.map((a) => {
        const box = pageBox(a.page);
        if (!box) return null;
        if (a.kind === "note") {
          const p = at(box, a.rects[0]);
          return (
            <button key={a.id} type="button" className={`ann-pin ann-${a.color}`} style={{ left: p.left, top: p.top }}
              aria-label={`Ghi chú trang ${a.page + 1}: ${a.note || "trống"}`} onClick={() => onOpen(a.id)} />
          );
        }
        return a.rects.map((r, i) => (
          <div key={`${a.id}-${i}`} className={`ann-hl ann-${a.color}${a.note ? " has-note" : ""}`} style={at(box, r)} />
        ));
      })}
    </>
  );
}

export function ColorPicker({ value, onPick }: { value?: Color; onPick(c: Color): void }) {
  const names: Record<Color, string> = { yellow: "vàng", green: "xanh lá", blue: "xanh dương", pink: "hồng" };
  return (
    <span className="colors">
      {COLORS.map((c) => (
        <button key={c} type="button" className={`swatch ann-${c}`} aria-pressed={value === c}
          aria-label={`Tô màu ${names[c]}`} onClick={() => onPick(c)} />
      ))}
    </span>
  );
}

/** Popover to edit one annotation. The note is plain text: rendered as a text node, never HTML. */
export function NoteEditor({
  a,
  pos,
  onSave,
  onDelete,
  onClose,
}: {
  a: Annotation;
  pos: { left: number; top: number };
  onSave(a: Annotation): void;
  onDelete(id: string): void;
  onClose(): void;
}) {
  const [note, setNote] = useState(a.note);
  const ta = useRef<HTMLTextAreaElement>(null);
  useEffect(() => ta.current?.focus(), []);
  const close = () => {
    if (note !== a.note) onSave({ ...a, note });
    onClose();
  };
  return (
    <div className="ann-pop" style={pos} role="dialog" aria-label="Sửa chú thích"
      onPointerUp={(e) => e.stopPropagation()}
      onKeyDown={(e) => e.key === "Escape" && close()}>
      {a.quote && <blockquote>{a.quote}</blockquote>}
      <textarea ref={ta} rows={4} maxLength={10000} placeholder="Ghi chú…" value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="row">
        <ColorPicker value={a.color} onPick={(color) => onSave({ ...a, note, color })} />
        <button type="button" onClick={() => onDelete(a.id)}>Xóa</button>
        <button type="button" className="primary" onClick={close}>Xong</button>
      </div>
    </div>
  );
}
