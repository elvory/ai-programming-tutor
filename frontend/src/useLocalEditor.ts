import { useEffect, useState } from "react";

type EditorComponent = typeof import("@monaco-editor/react").default;

/** Keep the app and backup controls independent from the optional editor chunk.
 * undefined: loading; null: use the controlled textarea for the rest of this visit.
 * A slow import must never replace a fallback in which the student has started typing.
 */
export function useLocalEditor() {
  const [Editor, setEditor] = useState<EditorComponent | null>();
  useEffect(() => {
    let active = true;
    const finish = (component: EditorComponent | null) => {
      if (!active) return;
      active = false;
      window.clearTimeout(timer);
      setEditor(() => component);
    };
    const timer = window.setTimeout(() => finish(null), 10_000);
    void import("./monaco").then(module => finish(module.LocalEditor), () => finish(null));
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, []);
  return Editor;
}
