// Typed API client for the Pocket "Trusted Ledger" backend. Shapes follow docs/API.md.
// All URLs are relative: nginx (prod) or the Vite proxy (dev) forwards /api to the api service.

export type Category = 'Groceries' | 'Transport' | 'Dining' | 'Shopping' | 'Bills' | 'Entertainment' | 'Other';
export const CATEGORIES: Category[] = ['Groceries', 'Transport', 'Dining', 'Shopping', 'Bills', 'Entertainment', 'Other'];

export interface Features {
  insights: boolean;
  chat: boolean;
  gemini_model: string | null;
  guard: string | null;
  reasons: Record<string, string>;
  reconcile_interval_seconds: number;
  chat_rate_limit_per_min: number;
}

export interface UserInfo {
  user_id: string;
  label: string;
  reason: string;
  country: string;
  onboarding_goal: string;
  as_of: string;
  txn_count: number;
}

export interface Transaction {
  id: number;
  user_id: string;
  bank_txn_id: string | null;
  event_date: string;
  amount_usd: number;
  merchant: string;
  category: string;
  category_source: string;
  original_category: string | null;
  status: 'active' | 'suspected_duplicate' | 'duplicate_confirmed';
  source: 'bank' | 'manual';
  recovered: boolean;
  gap_days: number | null;
  recovered_lag_s: number | null;
  duplicate_of: number | string | null;
  webhook_hits: number;
  note: string | null;
  tags: string[];
  created_at: string;
}

export interface Rule {
  id: number;
  user_id?: string;
  merchant: string;
  category: string;
  origin: string;
  learned_from_txn: string | null;
  hits: number;
  created_at: string;
  description: string;
}

export interface TxnList { items: Transaction[]; total: number; limit: number; offset: number }

export interface CategoryChange {
  transaction: Transaction;
  rule: Rule | null;
  rule_created: boolean;
  recategorized: Transaction[];
  recategorized_count: number;
}

export interface CategoryRow {
  category: string;
  amount_usd: number;
  share_pct: number;
  txn_count: number;
  rules: Rule[];
}

export interface ByCategoryRow {
  category: string;
  amount_usd: number;
  txn_count: number;
  share_pct: number;
  prior_amount_usd: number;
  change_pct: number | null;
  benchmark_share_pct: number | null;
}

export interface Summary {
  user_id: string;
  as_of: string;
  days: number;
  window: { from: string; to: string };
  total_spend_usd: number;
  txn_count: number;
  avg_daily_usd: number;
  prior: { from: string; to: string; total_spend_usd: number; txn_count: number };
  change_pct: number | null;
  top_category: string | null;
  by_category: ByCategoryRow[];
  excluded_duplicates: { count: number; amount_usd: number };
}

export interface TrendPoint { date: string; amount_usd: number; txn_count: number }

export type TrustStatus = 'complete' | 'partial' | 'stale';
export interface Completeness {
  user_id?: string;
  status: TrustStatus;
  score: number;
  reasons: { code?: string; message: string }[];
  missing_txns?: number;
  suspected_duplicates?: number;
  bank_txn_count?: number;
  ledger_txn_count?: number;
}

export interface ReconcileRun {
  id: number;
  trigger: 'scheduled' | 'manual' | 'testcase';
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  users_checked: number;
  missing_found: number;
  recovered: number;
  suspected_duplicates: number;
  extra_in_ledger: number;
  status: 'ok' | 'error';
  details?: unknown;
}

export interface ReconcileStatus {
  interval_seconds: number;
  auto_enabled: boolean;
  next_run_at: string | null;
  seconds_until_next: number | null;
  last_success_at?: string | null;
  running?: boolean;
  last_run?: ReconcileRun | null;
}

export interface PipelineEvent {
  id: number;
  ts: string;
  type: string;
  emoji: string;
  user_id: string | null;
  level: 'debug' | 'info' | 'warn' | 'error';
  message: string;
  data: Record<string, any>;
}

export interface FactCheck {
  passed: boolean;
  checked: { kind: string; value: number; ok: boolean }[];
  mismatches: any[];
  attempts: number;
  used_fallback: boolean;
}

export interface TimelineStep { step: string; status: 'ok' | 'warn' | 'error' | 'blocked'; message: string; ms: number | null; at_ms: number }

export interface Insight {
  id: number;
  user_id: string;
  created_at: string;
  as_of: string;
  window_days: number;
  title: string;
  text: string;
  amounts_used: number[];
  completeness: Completeness;
  warning: string | null;
  verified: boolean;
  factcheck: FactCheck;
  aggregates?: Record<string, any>;
  model: string;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  latency_ms: number;
  timeline?: TimelineStep[];
}

export interface PocketInsight {
  insight_id: string;
  generated_date: string;
  insight_type: string;
  window_days: number;
  category: string | null;
  claimed_amount_usd: number;
  verified_amount_usd: number;
  difference_usd: number;
  matches: boolean;
  explanation: string;
  text: string;
  duplicate_rows: string[];
  late_import_txns: string[];
}

export interface SuggestionParam {
  name: string;
  type: 'number' | 'category';
  label: string;
  default: number | string;
  min?: number;
  max?: number;
  options?: string[];
}
export interface SuggestionQuestion { id: string; intent: string; template: string; text: string; params: SuggestionParam[] }
export interface SuggestionTheme { id: string; title: string; questions: SuggestionQuestion[] }
export interface Suggestions { user_id: string; top_categories: string[]; themes: SuggestionTheme[] }

export interface ChatAction { label: string; action: 'open_transactions' | 'set_budget' | 'open_insights' | 'reconcile_now'; params: Record<string, any> }
export interface ChatChart {
  type: string;
  title: string;
  highlight: string[];
  data: { category: string; amount_usd: number; share_pct: number }[];
}
export interface ChatResponse {
  blocked: boolean;
  verdict: string;
  intent: string | null;
  badge: 'verified' | 'partial_data' | 'template' | 'blocked';
  verified: boolean;
  answer: string;
  completeness: Completeness | null;
  numbers_used: { label: string; value: number }[];
  suggested_actions: ChatAction[];
  charts: ChatChart[];
  factcheck: FactCheck | null;
  meta: {
    guard: { verdict: string; reason: string; latency_ms: number | null; model: string | null };
    gemini: { calls: number; model: string | null; tokens_in: number; tokens_out: number; cost_usd: number; latency_ms: number };
    total_ms: number;
  };
  source?: string | null;
  timeline: TimelineStep[];
  trace_id?: string;
  message_id: number;
}

export interface ChatHistoryMessage { id: number; role: 'user' | 'assistant'; content: string; meta: Record<string, any>; created_at: string }

export interface TestCaseInfo { id: string; user_id: string; kind: 'data' | 'chat'; title: string; summary: string; needs: string | null }
export interface TestRun {
  tc_id: string;
  title: string;
  user_id: string;
  status: 'passed' | 'failed' | 'error' | 'skipped';
  error?: string | null;
  reason?: string;
  duration_ms: number;
  input: Record<string, any>;
  actions: { call: string; request: any; response: any }[];
  processing: { step: number; type: string; emoji: string; message: string; ts: string; level: string; data: any }[];
  output: Record<string, any>;
  checks: { name: string; expected: any; actual: any; passed: boolean }[];
}

export interface Metrics {
  chat: { questions_total: number; from_default_questions: number; from_free_text: number; blocked_by_guard: number; blocked_by_verdict: Record<string, number> };
  llm: { by_kind: Record<string, { calls: number; tokens_in: number; tokens_out: number; cost_usd: number }>; total_cost_usd: number; total_calls: number };
  guard_savings: { gemini_calls_avoided: number; estimated_cost_avoided_usd: number };
  insights_generated: number;
}

export type ChaosAction = 'send-normal' | 'send-duplicate' | 'drop-webhook' | 'wrong-category' | 'burst' | 'bad-signature' | 'reset';
export interface ChaosResult { action: string; note: string; webhook_sent: boolean; delivery?: any; [k: string]: any }

// ---------------------------------------------------------------------------------------------- transport
export class ApiError extends Error {
  status: number;
  detail: string;
  body: any;
  constructor(status: number, detail: string, body: any) {
    super(detail);
    this.status = status;
    this.detail = detail;
    this.body = body;
  }
}

function describeDetail(d: any): string {
  if (typeof d === 'string') return d;
  if (Array.isArray(d)) return d.map((x) => (x?.msg ? `${(x.loc || []).slice(1).join('.')}: ${x.msg}` : String(x))).join('; ');
  return JSON.stringify(d ?? 'unknown_error');
}

async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      method,
      headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
  } catch (e: any) {
    if (e?.name === 'AbortError') throw e;
    throw new ApiError(0, 'network_error', null);
  }
  let data: any = null;
  const text = await res.text();
  if (text) {
    try { data = JSON.parse(text); } catch { data = text; }
  }
  if (!res.ok) throw new ApiError(res.status, describeDetail(data?.detail ?? data ?? res.statusText), data);
  return data as T;
}

const qs = (o: Record<string, string | number | undefined | null>) => {
  const p = new URLSearchParams();
  Object.entries(o).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') p.set(k, String(v)); });
  const s = p.toString();
  return s ? `?${s}` : '';
};

const get = <T,>(path: string, q: Record<string, any> = {}) => request<T>('GET', path + qs(q));
const post = <T,>(path: string, body: unknown = {}) => request<T>('POST', path, body);

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 0) return 'Cannot reach the API. Is the stack running?';
    if (e.detail === 'rate_limited') return `Rate limited. Try again in ${e.body?.retry_after_s ?? '?'}s.`;
    if (e.detail === 'feature_disabled') return 'This AI feature is disabled (no API keys configured).';
    return e.detail.replace(/_/g, ' ');
  }
  return e instanceof Error ? e.message : String(e);
}

export const api = {
  features: () => get<Features>('/api/features'),
  meta: () => get<{ categories: string[]; prices_usd_per_1m_tokens: Record<string, { input: number; output: number }>; currency: string; note: string }>('/api/meta'),
  users: () => get<{ users: UserInfo[] }>('/api/users'),
  rawEvents: (user_id: string) => get<{ user_id: string; events: Record<string, any>[] }>(`/api/users/${user_id}/raw-events`),
  demoReset: () => post<{ status: string; users: number; transactions: number }>('/api/demo/reset'),
  metrics: () => get<Metrics>('/api/metrics'),

  transactions: (q: { user_id: string; status?: string; category?: string; q?: string; limit?: number; offset?: number }) => get<TxnList>('/api/transactions', q),
  addTransaction: (b: { user_id: string; amount_usd: number; merchant: string; category?: string | null; event_date?: string | null; note?: string | null }) => post<Transaction>('/api/transactions', b),
  setCategory: (id: number, category: string) => request<CategoryChange>('PATCH', `/api/transactions/${id}/category`, { category }),
  duplicateDecision: (id: number, decision: 'confirm' | 'reject') => post<{ transaction: Transaction }>(`/api/transactions/${id}/duplicate`, { decision }),
  categories: (user_id: string, days = 30) => get<{ user_id: string; days: number; categories: CategoryRow[] }>('/api/categories', { user_id, days }),
  rules: (user_id: string) => get<{ user_id: string; rules: Rule[] }>('/api/rules', { user_id }),

  summary: (user_id: string, days = 30) => get<Summary>('/api/analytics/summary', { user_id, days }),
  byCategory: (user_id: string, days = 30) => get<{ by_category: ByCategoryRow[] }>('/api/analytics/by-category', { user_id, days }),
  trend: (user_id: string, days = 30) => get<{ series: TrendPoint[] }>('/api/analytics/trend', { user_id, days }),
  completeness: (user_id: string) => get<Completeness>('/api/completeness', { user_id }),
  completenessAll: () => get<{ users: Completeness[] }>('/api/completeness/all'),

  reconcile: () => post<ReconcileRun>('/api/reconcile'),
  reconcileStatus: () => get<ReconcileStatus>('/api/reconcile/status'),
  reconcileRuns: (limit = 20) => get<{ runs: ReconcileRun[] }>('/api/reconcile/runs', { limit }),
  reconcileAuto: (enabled: boolean) => post<ReconcileStatus>('/api/reconcile/auto', { enabled }),

  events: (limit = 100, user_id?: string) => get<{ events: PipelineEvent[] }>('/api/events', { limit, user_id }),
  chaos: (action: ChaosAction, body: Record<string, any>) => post<ChaosResult>(`/api/chaos/${action}`, body),

  generateInsight: (user_id: string, window_days: number) => post<Insight>('/api/insights/generate', { user_id, window_days, as_of: null }),
  insights: (user_id: string, limit = 20) => get<{ insights: Insight[] }>('/api/insights', { user_id, limit }),
  pocketInsights: (user_id: string) => get<{ user_id: string; insights: PocketInsight[] }>('/api/insights/pocket', { user_id }),

  suggestions: (user_id: string) => get<Suggestions>('/api/chat/suggestions', { user_id }),
  chat: (b: { user_id: string; message: string; source: 'default' | 'free_text'; suggestion_id?: string; params?: Record<string, any> }) => post<ChatResponse>('/api/chat', b),
  chatHistory: (user_id: string, limit = 100) => get<{ user_id: string; messages: ChatHistoryMessage[] }>('/api/chat/history', { user_id, limit }),
  clearChatHistory: (user_id: string) => request<{ deleted: number }>('DELETE', `/api/chat/history${qs({ user_id })}`),

  testcases: () => get<{ testcases: TestCaseInfo[] }>('/api/testcases'),
  runTestcase: (id: string) => post<TestRun>(`/api/testcases/${id}/run`),
};
