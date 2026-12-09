import { useEffect, useRef, useState } from 'react';
import {
  ArrowRight, BarChart3, Bot, Coins, Eye, Lightbulb, MessageSquare, PiggyBank, Repeat, Send, ShieldAlert, Tag, Trash2, TrendingUp, User, Wallet,
} from 'lucide-react';
import { api, errorMessage, ApiError, type ChatHistoryMessage, type ChatResponse, type SuggestionQuestion, type SuggestionTheme } from '../api';
import { useApp, useFetch } from '../state';
import { AnswerBubble } from '../components/ChatAnswer';
import { Badge, Card, ErrorNote, PageHeader, SectionTitle, Skeleton, Spinner } from '../components/ui';
import { cx, usdTiny } from '../utils';

type Item = { key: string; role: 'user' | 'assistant'; text: string; source?: string; res?: ChatResponse; error?: string; pending?: boolean };

const THEME_ICON: Record<string, JSX.Element> = {
  save_money: <PiggyBank className="h-4 w-4" />,
  check_category: <Tag className="h-4 w-4" />,
  trends: <TrendingUp className="h-4 w-4" />,
  subscriptions: <Repeat className="h-4 w-4" />,
  budget: <Wallet className="h-4 w-4" />,
};

const EMPTY_META: ChatResponse['meta'] = {
  guard: { verdict: 'allowed', reason: '', latency_ms: null, model: null },
  gemini: { calls: 0, model: null, tokens_in: 0, tokens_out: 0, cost_usd: 0, latency_ms: 0 },
  total_ms: 0,
};

function fromHistory(msgs: ChatHistoryMessage[]): Item[] {
  const out: Item[] = [];
  let lastVerdict = 'allowed';
  for (const m of msgs) {
    if (m.role === 'user') {
      lastVerdict = m.meta?.verdict ?? 'allowed';
      out.push({ key: `h${m.id}`, role: 'user', text: m.content, source: m.meta?.source });
    } else {
      const a = m.meta ?? {};
      const blocked = a.badge === 'blocked' || lastVerdict !== 'allowed';
      out.push({
        key: `h${m.id}`,
        role: 'assistant',
        text: m.content,
        res: {
          blocked,
          verdict: blocked ? (a.meta?.guard?.verdict ?? lastVerdict) : 'allowed',
          intent: a.intent ?? null,
          badge: blocked ? 'blocked' : (a.badge ?? 'verified'),
          verified: !!a.verified,
          answer: m.content,
          completeness: a.completeness ?? null,
          numbers_used: [],
          suggested_actions: a.suggested_actions ?? [],
          charts: a.charts ?? [],
          factcheck: a.factcheck ?? null,
          meta: a.meta ?? { ...EMPTY_META, guard: { ...EMPTY_META.guard, verdict: lastVerdict } },
          timeline: a.timeline ?? [],
          message_id: m.id,
        },
      });
    }
  }
  return out;
}

// ---------------------------------------------------------------------------------------------- suggestions
function QuestionCard({ q, disabled, onAsk }: { q: SuggestionQuestion; disabled: boolean; onAsk: (q: SuggestionQuestion, text: string, params: Record<string, any>) => void }) {
  const [vals, setVals] = useState<Record<string, any>>(() => Object.fromEntries(q.params.map((p) => [p.name, p.default])));
  const rendered = () => q.template.replace(/\$?\{(\w+)\}/g, (m, n) => (m.startsWith('$') ? '$' : '') + String(vals[n]));
  const submit = () => {
    const params: Record<string, any> = {};
    for (const p of q.params) {
      if (p.type === 'number') {
        let v = Number(vals[p.name]);
        if (!Number.isFinite(v)) v = Number(p.default);
        if (p.min != null) v = Math.max(p.min, v);
        if (p.max != null) v = Math.min(p.max, v);
        params[p.name] = v;
        vals[p.name] = v;
      } else params[p.name] = vals[p.name];
    }
    onAsk(q, q.params.length ? q.template.replace(/\$?\{(\w+)\}/g, (m, n) => (m.startsWith('$') ? '$' : '') + String(params[n])) : q.text, params);
  };

  if (q.params.length === 0) {
    return (
      <button disabled={disabled} onClick={submit} className="group flex w-full items-center justify-between gap-3 rounded-xl border border-white/[0.07] bg-white/[0.03] px-3.5 py-3 text-left text-sm text-slate-200 transition hover:border-emerald-400/40 hover:bg-emerald-400/[0.06] disabled:opacity-50">
        <span>{q.text}</span>
        <ArrowRight className="h-4 w-4 shrink-0 text-slate-600 transition group-hover:translate-x-0.5 group-hover:text-emerald-300" />
      </button>
    );
  }
  const parts = q.template.split(/(\$?\{\w+\})/g);
  return (
    <div className="flex items-center justify-between gap-3 rounded-xl border border-white/[0.07] bg-white/[0.03] px-3.5 py-2.5 text-sm text-slate-200 transition focus-within:border-emerald-400/40">
      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1.5">
        {parts.map((part, i) => {
          const m = part.match(/^(\$?)\{(\w+)\}$/);
          if (!m) return <span key={i}>{part}</span>;
          const p = q.params.find((x) => x.name === m[2]);
          if (!p) return <span key={i}>{part}</span>;
          return (
            <span key={i} className="inline-flex items-center">
              {m[1] && <span className="mr-0.5 text-emerald-300">$</span>}
              {p.type === 'category' ? (
                <select className="rounded-lg border border-emerald-400/30 bg-ink-900 px-2 py-1 text-sm font-medium text-emerald-200 outline-none focus:border-emerald-300" value={vals[p.name]} onChange={(e) => setVals({ ...vals, [p.name]: e.target.value })}>
                  {(p.options ?? []).map((o) => <option key={o}>{o}</option>)}
                </select>
              ) : (
                <input
                  type="number"
                  min={p.min}
                  max={p.max}
                  title={p.label}
                  className="w-20 rounded-lg border border-emerald-400/30 bg-ink-900 px-2 py-1 text-sm font-medium text-emerald-200 outline-none focus:border-emerald-300"
                  value={vals[p.name]}
                  onChange={(e) => setVals({ ...vals, [p.name]: e.target.value })}
                  onKeyDown={(e) => e.key === 'Enter' && !disabled && submit()}
                />
              )}
            </span>
          );
        })}
      </div>
      <button className="btn btn-sm btn-primary shrink-0" disabled={disabled} onClick={submit} aria-label={`Ask: ${rendered()}`}>
        Ask <ArrowRight className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

function ThemeCard({ theme, disabled, onAsk }: { theme: SuggestionTheme; disabled: boolean; onAsk: (q: SuggestionQuestion, text: string, params: Record<string, any>) => void }) {
  return (
    <Card className="p-4">
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-400/10 text-emerald-300">{THEME_ICON[theme.id] ?? <Lightbulb className="h-4 w-4" />}</span>
        {theme.title}
      </div>
      <div className="space-y-2">
        {theme.questions.map((q) => <QuestionCard key={q.id} q={q} disabled={disabled} onAsk={onAsk} />)}
      </div>
    </Card>
  );
}

// ---------------------------------------------------------------------------------------------- pending
const PENDING_STEPS = ['guard', 'verified data', 'data trust', 'Gemini', 'fact-check'];
function PendingBubble() {
  const [i, setI] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setI((x) => Math.min(x + 1, PENDING_STEPS.length - 1)), 750);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="animate-fade-up rounded-2xl border border-white/[0.08] bg-white/[0.035] p-4">
      <div className="flex flex-wrap items-center gap-1.5">
        {PENDING_STEPS.map((s, idx) => (
          <span key={s} className={cx('inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium transition', idx < i ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300' : idx === i ? 'border-sky-400/40 bg-sky-400/10 text-sky-200' : 'border-white/10 text-slate-600')}>
            {idx === i && <Spinner className="h-3 w-3" />}
            {s}
          </span>
        ))}
      </div>
      <div className="mt-3 space-y-2"><Skeleton className="h-3 w-5/6" /><Skeleton className="h-3 w-2/3" /></div>
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- page
export default function Chat() {
  const { userId, features, chatPrefill, dataVersion, toast, bump } = useApp();
  const [items, setItems] = useState<Item[]>([]);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState('');
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const prefillNonce = useRef(0);
  const seq = useRef(0);

  const sugg = useFetch(() => api.suggestions(userId), [userId], userId);
  const metrics = useFetch(() => api.metrics(), [dataVersion, items.length]);

  // history per user
  useEffect(() => {
    let off = false;
    setItems([]);
    api.chatHistory(userId).then((h) => { if (!off) setItems(fromHistory(h.messages)); }).catch(() => {});
    return () => { off = true; };
  }, [userId]);

  // "Ask about this" from the dashboard: prefill the free-text box
  useEffect(() => {
    if (chatPrefill && chatPrefill.nonce !== prefillNonce.current) {
      prefillNonce.current = chatPrefill.nonce;
      setText(chatPrefill.text);
      setTimeout(() => inputRef.current?.focus(), 50);
    }
  }, [chatPrefill]);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [items]);

  const ask = async (message: string, source: 'default' | 'free_text', suggestion_id?: string, params?: Record<string, any>) => {
    const msg = message.trim();
    if (!msg || busy) return;
    const id = ++seq.current;
    setBusy(true);
    setItems((p) => [...p, { key: `u${id}`, role: 'user', text: msg, source }, { key: `a${id}`, role: 'assistant', text: '', pending: true }]);
    try {
      const res = await api.chat({ user_id: userId, message: msg, source, suggestion_id, params });
      setItems((p) => p.map((it) => (it.key === `a${id}` ? { key: it.key, role: 'assistant', text: res.answer, res } : it)));
      bump();
    } catch (e) {
      const m = errorMessage(e);
      setItems((p) => p.map((it) => (it.key === `a${id}` ? { key: it.key, role: 'assistant', text: '', error: m } : it)));
      toast({ tone: e instanceof ApiError && e.detail === 'rate_limited' ? 'warn' : 'error', title: 'Chat request failed', text: m });
    } finally {
      setBusy(false);
    }
  };

  const clear = async () => {
    try {
      const r = await api.clearChatHistory(userId);
      setItems([]);
      toast({ tone: 'info', title: `Cleared ${r.deleted} messages` });
    } catch (e) {
      toast({ tone: 'error', title: 'Could not clear history', text: errorMessage(e) });
    }
  };

  const sendFree = () => {
    if (!text.trim()) return;
    const t = text;
    setText('');
    ask(t, 'free_text');
  };

  const m = metrics.data;
  return (
    <div>
      <PageHeader
        title="AI Finance Chat"
        subtitle={
          <>
            Pick one of the most-asked questions or ask your own. Every question passes the <b className="text-slate-200">{features?.guard ?? 'jev'} guard</b>, is answered only from <b className="text-slate-200">verified ledger aggregates</b>, and every number is <b className="text-slate-200">fact-checked</b> before you see it.
          </>
        }
        right={
          features && (
            <div className="flex items-center gap-2">
              {features.guard && <Badge tone="emerald" icon={<ShieldAlert className="h-3 w-3" />}>guard: {features.guard}</Badge>}
              {features.gemini_model && <Badge tone="sky">{features.gemini_model}</Badge>}
              <Badge tone="slate">{features.chat_rate_limit_per_min}/min limit</Badge>
            </div>
          )
        }
      />

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        {/* ---- left: the most-asked questions first ---- */}
        <div className="space-y-4">
          <SectionTitle title="Most asked questions" icon={<Lightbulb className="h-4 w-4" />} right={sugg.data && <span className="text-xs text-slate-500">personalized: {sugg.data.top_categories.join(' · ')}</span>} />
          {sugg.error && <ErrorNote error={sugg.error} onRetry={sugg.reload} />}
          {!sugg.data && !sugg.error && [0, 1, 2].map((i) => <Skeleton key={i} className="h-36" />)}
          {sugg.data?.themes.map((t) => (
            <ThemeCard key={t.id} theme={t} disabled={busy} onAsk={(q, txt, params) => ask(txt, 'default', q.id, params)} />
          ))}

          <div className="flex items-center gap-2 rounded-xl border border-dashed border-white/10 px-4 py-3 text-sm text-slate-400">
            <MessageSquare className="h-4 w-4 shrink-0 text-slate-500" />
            Didn't find your question? Type your own in the chat on the right.
          </div>

          {m && (
            <Card className="p-4">
              <SectionTitle title="Pitch metrics (live)" icon={<BarChart3 className="h-4 w-4" />} />
              <div className="grid grid-cols-2 gap-3 text-center sm:grid-cols-4">
                <Stat label="questions" value={m.chat.questions_total} />
                <Stat label="from default list" value={m.chat.from_default_questions} tone="text-emerald-300" />
                <Stat label="free text" value={m.chat.from_free_text} />
                <Stat label="blocked by guard" value={m.chat.blocked_by_guard} tone="text-rose-300" />
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 border-t border-white/[0.06] pt-3 text-xs text-slate-400">
                <span className="inline-flex items-center gap-1"><Coins className="h-3.5 w-3.5" /> LLM spend so far <b className="text-emerald-300">{usdTiny(m.llm.total_cost_usd)}</b> over {m.llm.total_calls} calls</span>
                <span>Gemini calls avoided by guard: <b className="text-rose-300">{m.guard_savings.gemini_calls_avoided}</b> (~{usdTiny(m.guard_savings.estimated_cost_avoided_usd)} saved)</span>
              </div>
            </Card>
          )}
        </div>

        {/* ---- right: conversation ---- */}
        <div className="xl:sticky xl:top-[84px] xl:self-start">
          <Card className="flex h-[calc(100vh-240px)] min-h-[520px] flex-col overflow-hidden">
            <div className="flex items-center justify-between border-b border-white/[0.06] px-5 py-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-white"><Bot className="h-4 w-4 text-emerald-300" /> Conversation · {userId}</div>
              <button className="btn btn-sm" onClick={clear} disabled={!items.length || busy}><Trash2 className="h-3.5 w-3.5" /> Clear</button>
            </div>
            <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
              {items.length === 0 && (
                <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
                  <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-emerald-400/10 text-emerald-300"><Eye className="h-7 w-7" /></div>
                  <div className="text-base font-semibold text-white">Ask anything about your own spending</div>
                  <p className="max-w-sm text-sm text-slate-400">Answers come with a Verified / Partial-data badge and a collapsible timeline of the guard, data, trust, Gemini and fact-check steps.</p>
                </div>
              )}
              {items.map((it) =>
                it.role === 'user' ? (
                  <div key={it.key} className="flex animate-fade-up justify-end gap-2">
                    <div className="max-w-[85%] rounded-2xl rounded-tr-md bg-gradient-to-br from-emerald-400/90 to-teal-500/90 px-4 py-2.5 text-sm font-medium text-ink-950 shadow-lg">
                      {it.text}
                      {it.source === 'default' && <span className="ml-2 rounded bg-black/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase">default</span>}
                    </div>
                    <span className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-white/10 text-slate-300"><User className="h-4 w-4" /></span>
                  </div>
                ) : (
                  <div key={it.key} className="max-w-[96%]">
                    {it.pending ? <PendingBubble /> : it.error ? <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">{it.error}</div> : it.res ? <AnswerBubble res={it.res} /> : null}
                  </div>
                ),
              )}
              <div ref={endRef} />
            </div>
            <div className="border-t border-white/[0.06] bg-white/[0.02] px-4 py-3">
              <div className="flex gap-2">
                <textarea
                  ref={inputRef}
                  className="input min-h-[44px] resize-none"
                  rows={1}
                  maxLength={500}
                  placeholder="Didn't find your question? Ask your own, e.g. Can I afford a $300 weekend trip?"
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendFree(); } }}
                />
                <button className="btn btn-primary self-stretch px-4" disabled={busy || !text.trim()} onClick={sendFree} aria-label="Send">
                  {busy ? <Spinner /> : <Send className="h-4 w-4" />}
                </button>
              </div>
              <div className="mt-1 flex justify-between text-[11px] text-slate-600"><span>Enter to send · Shift+Enter for a new line</span><span>{text.length}/500</span></div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone?: string }) {
  return (
    <div className="rounded-xl bg-white/[0.04] px-2 py-2.5">
      <div className={cx('text-2xl font-bold tabular-nums text-white', tone)}>{value}</div>
      <div className="text-[10px] uppercase tracking-wide text-slate-500">{label}</div>
    </div>
  );
}
