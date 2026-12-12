import { useEffect, useEffectEvent, useState } from 'react';

export type LoadResult<T> = { ok: true; data: T } | { ok: false; error: unknown };

interface Loaded<T> {
  key: string;
  result: LoadResult<T>;
  /** Latest successful data of any key, kept to render stable controls while reloading. */
  lastData: T | null;
}

export interface KeyedRequest<T> {
  /** Result for the current key, or `null` while it is loading. */
  result: LoadResult<T> | null;
  /** Latest successful data, possibly of an older key. Never use it as the current data. */
  lastData: T | null;
}

/**
 * Load data whenever `key` changes (the key must encode every request input).
 *
 * The previous request is aborted and a response for an older key is discarded, so a late
 * response never overwrites the latest selection (spec 6.9 race condition rule).
 */
export function useKeyedRequest<T>(
  key: string,
  load: (signal: AbortSignal) => Promise<T>,
): KeyedRequest<T> {
  const [loaded, setLoaded] = useState<Loaded<T> | null>(null);
  const start = useEffectEvent((signal: AbortSignal) => load(signal));

  useEffect(() => {
    const controller = new AbortController();
    start(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted)
          setLoaded({ key, result: { ok: true, data }, lastData: data });
      },
      (error: unknown) => {
        if (!controller.signal.aborted)
          setLoaded((prev) => ({
            key,
            result: { ok: false, error },
            lastData: prev?.lastData ?? null,
          }));
      },
    );
    return () => controller.abort();
  }, [key]);

  return {
    result: loaded?.key === key ? loaded.result : null,
    lastData: loaded?.lastData ?? null,
  };
}
