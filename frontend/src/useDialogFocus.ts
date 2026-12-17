import { useLayoutEffect, useRef } from "react";

const focusable = 'a[href], summary, button:enabled, input:enabled:not([hidden]), select:enabled, textarea:enabled, [tabindex="0"]';

/** Keep dialog keyboard navigation local and restore the actual invoking control. */
export function useDialogFocus() {
  const root = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const previous = document.activeElement;
    const element = root.current;
    if (!element) return;
    const first = element.querySelector<HTMLElement>("[data-initial-focus]") ??
      element.querySelector<HTMLElement>(focusable);
    first?.focus();
    function trap(event: KeyboardEvent) {
      if (!element || event.key !== "Tab") return;
      const items = Array.from(element.querySelectorAll<HTMLElement>(focusable))
        .filter((item) => item.getClientRects().length > 0);
      if (!items.length) return;
      const index = items.findIndex((item) => item === document.activeElement);
      if (index < 0 || (event.shiftKey ? index === 0 : index === items.length - 1)) {
        event.preventDefault();
        items[event.shiftKey ? items.length - 1 : 0].focus();
      }
    }
    document.addEventListener("keydown", trap, true);
    return () => {
      document.removeEventListener("keydown", trap, true);
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true });
    };
  }, []);
  return root;
}
