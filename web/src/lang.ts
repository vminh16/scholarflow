// UI is Vietnamese; language names come from the browser, e.g. "fr" -> "Tiếng Pháp"
const names = new Intl.DisplayNames(["vi"], { type: "language" });
export const langName = (code: string) => {
  const n = names.of(code) ?? code;
  return n[0].toUpperCase() + n.slice(1);
};
