import { useCallback, useSyncExternalStore } from 'react';

/**
 * Subscribe to a CSS media query. Where `matchMedia` is unavailable (e.g. jsdom),
 * `fallback` is returned.
 */
export function useMediaQuery(query: string, fallback: boolean): boolean {
  const subscribe = useCallback(
    (onChange: () => void) => {
      if (typeof window.matchMedia !== 'function') return () => {};
      const list = window.matchMedia(query);
      list.addEventListener('change', onChange);
      return () => list.removeEventListener('change', onChange);
    },
    [query],
  );
  const getSnapshot = () =>
    typeof window.matchMedia === 'function' ? window.matchMedia(query).matches : fallback;
  return useSyncExternalStore(subscribe, getSnapshot, () => fallback);
}

/** Tailwind `md` breakpoint: PC table at >= 768px, cards below (spec 6.9). */
export const DESKTOP_QUERY = '(min-width: 768px)';
