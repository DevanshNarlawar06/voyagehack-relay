import { useEffect, type RefObject } from "react";

/** Call `onMove` with the element's position and the window height, now and whenever the page scrolls or resizes. */
export function useScrollRect(ref: RefObject<HTMLElement | null>, onMove: (rect: DOMRect, height: number) => void) {
  useEffect(() => {
    let raf = 0;
    const measure = () => {
      raf = 0;
      if (ref.current) onMove(ref.current.getBoundingClientRect(), innerHeight);
    };
    const queue = () => {
      raf ||= requestAnimationFrame(measure);
    };
    measure();
    addEventListener("scroll", queue, { passive: true });
    addEventListener("resize", queue);
    return () => {
      cancelAnimationFrame(raf);
      removeEventListener("scroll", queue);
      removeEventListener("resize", queue);
    };
  }, [ref, onMove]);
}
