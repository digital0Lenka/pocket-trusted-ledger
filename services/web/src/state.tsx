import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  api,
  errorMessage,
  type Completeness,
  type Features,
  type PipelineEvent,
  type ReconcileStatus,
  type UserInfo,
} from './api';

export interface ToastItem { id: number; tone: 'success' | 'error' | 'info' | 'warn'; title: string; text?: string }

interface AppCtx {
  features: Features | null;
  users: UserInfo[];
  userId: string;
  user: UserInfo | undefined;
  setUserId: (id: string) => void;
  completeness: Completeness | null;
  completenessAll: Record<string, Completeness>;
  refreshCompleteness: () => void;
  reconcile: ReconcileStatus | null;
  refreshReconcile: () => void;
  events: PipelineEvent[]; // newest first
  sseConnected: boolean;
  clearEvents: () => void;
  dataVersion: number;
  bump: () => void;
  toasts: ToastItem[];
  toast: (t: Omit<ToastItem, 'id'>) => void;
  dismissToast: (id: number) => void;
  chatPrefill: { text: string; nonce: number } | null;
  setChatPrefill: (text: string) => void;
  bootError: string | null;
}

const Ctx = createContext<AppCtx>(null as unknown as AppCtx);
export const useApp = () => useContext(Ctx);

const DATA_EVENTS = new Set([
  'TXN_STORED', 'DUPLICATE_BLOCKED', 'SUSPECTED_DUPLICATE', 'DUPLICATE_CONFIRMED', 'DUPLICATE_REJECTED', 'RECONCILED', 'MANUAL_TXN',
  'CATEGORY_CORRECTED', 'RULE_LEARNED', 'RECATEGORIZED', 'DEMO_RESET', 'INSIGHT_READY', 'TESTCASE_FINISHED',
]);
const RECONCILE_EVENTS = new Set(['RECONCILED', 'RECONCILE_OK', 'RECONCILE_STARTED', 'RECONCILE_ERROR', 'DEMO_RESET', 'TESTCASE_FINISHED']);
const MAX_EVENTS = 500;

export function AppProvider({ children }: { children: ReactNode }) {
  const [features, setFeatures] = useState<Features | null>(null);
  const [users, setUsers] = useState<UserInfo[]>([]);
  const [userId, setUserIdState] = useState<string>(() => localStorage.getItem('pocket.user') || 'U0002');
  const [completeness, setCompleteness] = useState<Completeness | null>(null);
  const [completenessAll, setCompletenessAll] = useState<Record<string, Completeness>>({});
  const [reconcile, setReconcile] = useState<ReconcileStatus | null>(null);
  const [events, setEvents] = useState<PipelineEvent[]>([]);
  const [sseConnected, setSseConnected] = useState(false);
  const [dataVersion, setDataVersion] = useState(0);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [chatPrefill, setPrefill] = useState<{ text: string; nonce: number } | null>(null);
  const [bootError, setBootError] = useState<string | null>(null);

  const userRef = useRef(userId);
  userRef.current = userId;
  const toastId = useRef(1);

  const dismissToast = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const toast = useCallback((t: Omit<ToastItem, 'id'>) => {
    const id = toastId.current++;
    setToasts((prev) => [...prev.slice(-3), { ...t, id }]);
    setTimeout(() => dismissToast(id), t.tone === 'error' ? 7000 : 4500);
  }, [dismissToast]);

  const setUserId = useCallback((id: string) => {
    localStorage.setItem('pocket.user', id);
    setUserIdState(id);
  }, []);

  // ---- boot: features + users -----------------------------------------------------------------
  useEffect(() => {
    let cancelled = false;
    const boot = async () => {
      try {
        const [f, u] = await Promise.all([api.features(), api.users()]);
        if (cancelled) return;
        setFeatures(f);
        setUsers(u.users);
        setBootError(null);
        if (!u.users.some((x) => x.user_id === userRef.current) && u.users.length) setUserIdState(u.users[0].user_id);
      } catch (e) {
        if (cancelled) return;
        setBootError(errorMessage(e));
        setTimeout(boot, 3000);
      }
    };
    boot();
    return () => { cancelled = true; };
  }, []);

  // ---- polling: completeness (per user + all), reconcile status ---------------------------------
  const refreshCompleteness = useCallback(() => {
    const id = userRef.current;
    api.completeness(id).then((c) => { if (userRef.current === id) setCompleteness(c); }).catch(() => {});
    api.completenessAll().then((r) => setCompletenessAll(Object.fromEntries(r.users.map((c) => [c.user_id as string, c])))).catch(() => {});
  }, []);
  const refreshReconcile = useCallback(() => {
    api.reconcileStatus().then(setReconcile).catch(() => {});
  }, []);

  useEffect(() => {
    setCompleteness(null);
    refreshCompleteness();
    const t = setInterval(refreshCompleteness, 4000);
    return () => clearInterval(t);
  }, [userId, refreshCompleteness]);

  useEffect(() => {
    refreshReconcile();
    const t = setInterval(refreshReconcile, 5000);
    return () => clearInterval(t);
  }, [refreshReconcile]);

  // ---- global SSE hub -------------------------------------------------------------------------------
  const lastId = useRef(0);
  const bumpTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const bump = useCallback(() => setDataVersion((v) => v + 1), []);

  const onEvent = useCallback((ev: PipelineEvent) => {
    if (ev.id <= lastId.current) return;
    lastId.current = ev.id;
    setEvents((prev) => [ev, ...prev].slice(0, MAX_EVENTS));
    if (DATA_EVENTS.has(ev.type)) {
      if (bumpTimer.current) clearTimeout(bumpTimer.current);
      bumpTimer.current = setTimeout(() => {
        setDataVersion((v) => v + 1);
        refreshCompleteness();
      }, 450);
    }
    if (RECONCILE_EVENTS.has(ev.type)) {
      refreshReconcile();
      refreshCompleteness();
    }
    if (ev.type === 'GAP_DETECTED') refreshCompleteness();
  }, [refreshCompleteness, refreshReconcile]);

  useEffect(() => {
    let es: EventSource | null = null;
    let cancelled = false;
    (async () => {
      try {
        const h = await api.events(150);
        if (!cancelled) {
          const asc = [...h.events].sort((a, b) => a.id - b.id);
          lastId.current = asc.length ? asc[asc.length - 1].id : 0;
          setEvents([...asc].reverse());
        }
      } catch { /* the stream below still works */ }
      if (cancelled) return;
      es = new EventSource(`/api/events/stream?since_id=${lastId.current}`);
      es.onopen = () => setSseConnected(true);
      es.onerror = () => setSseConnected(false);
      es.onmessage = (m) => {
        try { onEvent(JSON.parse(m.data) as PipelineEvent); } catch { /* ignore malformed frame */ }
      };
    })();
    return () => { cancelled = true; es?.close(); };
  }, [onEvent]);

  const clearEvents = useCallback(() => setEvents([]), []);
  const setChatPrefill = useCallback((text: string) => setPrefill({ text, nonce: Date.now() }), []);

  const value = useMemo<AppCtx>(
    () => ({
      features, users, userId, user: users.find((u) => u.user_id === userId), setUserId,
      completeness, completenessAll, refreshCompleteness, reconcile, refreshReconcile,
      events, sseConnected, clearEvents, dataVersion, bump, toasts, toast, dismissToast,
      chatPrefill, setChatPrefill, bootError,
    }),
    [features, users, userId, setUserId, completeness, completenessAll, refreshCompleteness, reconcile, refreshReconcile,
      events, sseConnected, clearEvents, dataVersion, bump, toasts, toast, dismissToast, chatPrefill, setChatPrefill, bootError],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

// ---- generic hooks ------------------------------------------------------------------------------------
export function useFetch<T>(fn: () => Promise<T>, deps: unknown[], resetKey?: unknown) {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const seq = useRef(0);

  useEffect(() => {
    setData(null);
    setLoading(true);
    setError(null);
  }, [resetKey]);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const load = useCallback(async () => {
    const id = ++seq.current;
    try {
      const d = await fn();
      if (id === seq.current) { setData(d); setError(null); }
    } catch (e) {
      if (id === seq.current) setError(errorMessage(e));
    } finally {
      if (id === seq.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  useEffect(() => { load(); }, [load]);
  return { data, loading, error, reload: load, setData };
}

export function useNow(intervalMs = 1000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(t);
  }, [intervalMs]);
  return now;
}
