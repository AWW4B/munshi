import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Small data-fetching state machine used across pages.
 *
 * Fetchers receive an AbortSignal. Requests are cancelled when superseded or
 * unmounted, and a sequence guard prevents an older response from winning a
 * race even when the underlying request cannot be cancelled.
 *
 * @param {(signal: AbortSignal) => Promise<unknown>} fetcher async data source
 * @param {Array} [deps] dependency list; refetch on change
 * @param {{enabled?: boolean}} [options] set `enabled: false` to defer
 */
export function useResource(fetcher, deps = [], { enabled = true } = {}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(enabled);
  const [error, setError] = useState(null);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const mountedRef = useRef(false);
  const abortRef = useRef(null);
  const sequenceRef = useRef(0);

  useEffect(() => {
    // React StrictMode runs setup → cleanup → setup in development. Resetting
    // this flag during setup keeps the second, real request eligible to render.
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      sequenceRef.current += 1;
      abortRef.current?.abort();
    };
  }, []);

  const refetch = useCallback(async () => {
    if (!mountedRef.current) return null;
    const sequence = ++sequenceRef.current;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setLoading(true);
    setError(null);
    try {
      const result = await fetcherRef.current(controller.signal);
      if (mountedRef.current && sequence === sequenceRef.current) setData(result);
      return result;
    } catch (err) {
      if (
        mountedRef.current &&
        sequence === sequenceRef.current &&
        err?.name !== "AbortError"
      ) {
        setError(err);
      }
      return null;
    } finally {
      if (mountedRef.current && sequence === sequenceRef.current) {
        setLoading(false);
        abortRef.current = null;
      }
    }
  }, []);

  useEffect(() => {
    if (enabled) {
      refetch();
    } else {
      sequenceRef.current += 1;
      abortRef.current?.abort();
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, enabled]);

  return { data, loading, error, refetch, setData };
}

/** Debounce a rapidly-changing value (e.g. search box input). */
export function useDebouncedValue(value, delay = 300) {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}
