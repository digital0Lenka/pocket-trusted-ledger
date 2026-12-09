import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import {
  AlertTriangle, ArrowRight, BadgeCheck, Ban, ChevronDown, Coins, Cpu, FileText, Gauge, Lock, RefreshCw, ShieldCheck, ShieldAlert, Sparkles, Timer, Wallet, List, Database,
} from 'lucide-react';
import { api, errorMessage, type ChatAction, type ChatResponse, type TimelineStep } from '../api';
import { useApp } from '../state';
import { Badge } from './ui';
import { catColor, cx, pct, usd, usdTiny } from '../utils';

// ---------------------------------------------------------------------------------------------- actions
export function useChatActions() {
  const navigate = useNavigate();
  const { toast, bump, refreshCompleteness, refreshReconcile } = useApp();
  return async (a: ChatAction) => {
    switch (a.action) {
      case 'open_transactions':
        navigate(a.params?.category ? `/transactions?category=${encodeURIComponent(a.params.category)}` : '/transactions');
        break;
      case 'open_insights':
        navigate('/insights');
        break;
      case 'set_budget': {
        // front-end only (no budget endpoint yet): remember it locally so the demo feels complete
        const store = JSON.parse(localStorage.getItem('pocket.budgets') || '{}');
        store[a.params.category] = a.params.amount_usd;
        localStorage.setItem('pocket.budgets', JSON.stringify(store));
        toast({ tone: 'success', title: `Budget set: ${a.params.category} ${usd(a.params.amount_usd)}/month`, text: 'Saved in this browser (demo: no budget endpoint yet).' });
        break;
      }
      case 'reconcile_now':
        try {
          const r = await api.reconcile();
          toast({ tone: 'success', title: `Reconciled: +${r.recovered} recovered`, text: 'Ask again to get a verified answer.' });
          bump(); refreshCompleteness(); refreshReconcile();
        } catch (e) {
          toast({ tone: 'error', title: 'Reconcile failed', text: errorMessage(e) });
        }
        break;
    }
  };
}

// ---------------------------------------------------------------------------------------------- pipeline
/** Which guard ran: the backend reports model "gemini:<model>" for the Gemini fallback guard, else jev. */
const guardLabel = (res: any): string => (String(res?.meta?.guard?.model ?? '').startsWith('gemini:') ? 'Gemini' : 'jev');

type StageId = 'jev' | 'data' | 'trust' | 'gemini' | 'factcheck';
const STAGES: { id: StageId; label: string; icon: JSX.Element }[] = [
  { id: 'jev', label: 'guard', icon: <Lock className="h-4 w-4" /> },
  { id: 'data', label: 'Verified data', icon: <Database className="h-4 w-4" /> },
  { id: 'trust', label: 'Data trust', icon: <ShieldCheck className="h-4 w-4" /> },
  { id: 'gemini', label: 'Gemini', icon: <Cpu className="h-4 w-4" /> },
  { id: 'factcheck', label: 'Fact-check', icon: <BadgeCheck className="h-4 w-4" /> },
];

const stageOf = (step: string): StageId | null => {
  if (['CHAT_QUESTION', 'GUARD_PASSED', 'GUARD_BLOCKED', 'GUARD_ERROR'].includes(step)) return 'jev';
  if (['INTENT_DETECTED', 'AGGREGATES_READY'].includes(step)) return 'data';
  if (step === 'TRUST_CHECK') return 'trust';
  if (['GEMINI_CALL', 'REGENERATING'].includes(step)) return 'gemini';
  if (['FACTCHECK_PASSED', 'FACTCHECK_FAILED', 'FALLBACK_TEMPLATE'].includes(step)) return 'factcheck';
  return null;
};

const rank = { ok: 0, warn: 1, blocked: 2, error: 3 } as const;

function stageInfo(res: ChatResponse) {
  const out = STAGES.map((s) => {
    const steps = (res.timeline || []).filter((t) => stageOf(t.step) === s.id);
    const worst = steps.reduce<TimelineStep['status']>((w, t) => (rank[t.status] > rank[w] ? t.status : w), 'ok');
    const ms = steps.reduce((a, t) => a + (t.ms ?? 0), 0);
    return { ...s, steps, status: steps.length ? worst : null, ms };
  });
  return out;
}

const stageTone = (status: string | null, blockedRun: boolean, id: StageId) => {
  if (status === null) return { box: 'border-white/10 bg-white/[0.02] text-slate-600', label: 'skipped' };
  if (status === 'blocked' || status === 'error') return { box: 'border-rose-500/40 bg-rose-500/10 text-rose-200', label: status };
  if (status === 'warn') return { box: 'border-amber-500/40 bg-amber-500/10 text-amber-200', label: 'caveat' };
  return { box: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-200', label: 'ok' };
};

export function PipelineTimeline({ res, defaultOpen = false }: { res: ChatResponse; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const stages = stageInfo(res);
  const g = res.meta?.gemini;
  const detail = (id: StageId): string => {
    switch (id) {
      case 'jev': return `${res.meta?.guard?.verdict ?? '-'}${res.meta?.guard?.latency_ms != null ? ` · ${res.meta.guard.latency_ms} ms` : ''}`;
      case 'data': return res.intent ?? 'no data step';
      case 'trust': return res.completeness ? `${res.completeness.status} · ${res.completeness.score}` : 'n/a';
      case 'gemini': return g && g.calls ? `${g.tokens_in} in / ${g.tokens_out} out · ${usdTiny(g.cost_usd)}` : '0 tokens · $0';
      case 'factcheck': return res.factcheck ? (res.factcheck.passed ? `passed · ${res.factcheck.attempts} attempt${res.factcheck.attempts > 1 ? 's' : ''}` : 'failed') + (res.factcheck.used_fallback ? ' · template' : '') : 'n/a';
    }
  };
  return (
    <div className="mt-3 rounded-xl border border-white/[0.07] bg-black/20">
      <button onClick={() => setOpen((o) => !o)} className="flex w-full items-center justify-between gap-3 px-3.5 py-2.5 text-left text-xs font-semibold uppercase tracking-wider text-slate-400 hover:text-slate-200">
        <span className="flex items-center gap-2"><List className="h-3.5 w-3.5" /> Pipeline timeline <span className="font-normal normal-case tracking-normal text-slate-500">· {res.meta?.total_ms ?? 0} ms total</span></span>
        <ChevronDown className={cx('h-4 w-4 transition', open && 'rotate-180')} />
      </button>
      {open && (
        <div className="animate-fade-up border-t border-white/[0.06] p-3.5">
          <div className="flex items-stretch gap-1.5 overflow-x-auto">
            {stages.map((s, i) => {
              const t = stageTone(s.status, res.blocked, s.id);
              return (
                <div key={s.id} className="flex items-center gap-1.5">
                  <div className={cx('min-w-[148px] rounded-xl border px-3 py-2.5', t.box)}>
                    <div className="flex items-center gap-1.5 text-xs font-semibold">{s.icon}{s.label}</div>
                    <div className="mt-1 text-[11px] opacity-90">{s.status === null ? 'skipped · 0 tokens' : detail(s.id)}</div>
                    <div className="mt-0.5 text-[11px] tabular-nums opacity-70">{s.status === null ? '-' : s.ms ? `${s.ms} ms` : t.label}</div>
                  </div>
                  {i < stages.length - 1 && <ArrowRight className="h-4 w-4 shrink-0 text-slate-600" />}
                </div>
              );
            })}
          </div>
          <ol className="mt-3 space-y-1 font-mono text-[11px]">
            {(res.timeline || []).map((t, i) => (
              <li key={i} className="flex gap-2 text-slate-400">
                <span className={cx('w-12 shrink-0 text-right tabular-nums', t.status === 'ok' ? 'text-emerald-400' : t.status === 'warn' ? 'text-amber-300' : 'text-rose-300')}>+{t.at_ms}ms</span>
                <span className="w-36 shrink-0 text-slate-300">{t.step}</span>
                <span className="min-w-0 flex-1 truncate" title={t.message}>{t.message}</span>
                {t.ms != null && <span className="shrink-0 text-slate-500">{t.ms}ms</span>}
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------------------------- badge
export function AnswerBadge({ res }: { res: ChatResponse }) {
  if (res.badge === 'verified') return <Badge tone="emerald" icon={<BadgeCheck className="h-3.5 w-3.5" />} className="!text-xs">Verified</Badge>;
  if (res.badge === 'partial_data') return <Badge tone="amber" icon={<AlertTriangle className="h-3.5 w-3.5" />} className="!text-xs">Partial data</Badge>;
  if (res.badge === 'template') return <Badge tone="violet" icon={<FileText className="h-3.5 w-3.5" />} className="!text-xs" title="Fact-check failed twice, so a deterministic answer was used. Numbers are still verified.">Template · numbers verified</Badge>;
  return <Badge tone="rose" icon={<Ban className="h-3.5 w-3.5" />} className="!text-xs">Blocked</Badge>;
}

const verdictText: Record<string, string> = {
  spam: 'spam',
  inappropriate: 'inappropriate content',
  off_topic: 'off topic',
  prompt_injection: 'prompt injection',
  guard_unavailable: 'guard unavailable (fail closed)',
};

// ---------------------------------------------------------------------------------------------- bubble
export function AnswerBubble({ res, defaultTimelineOpen }: { res: ChatResponse; defaultTimelineOpen?: boolean }) {
  const doAction = useChatActions();
  const g = res.meta?.gemini;

  if (res.blocked) {
    return (
      <div className="animate-fade-up rounded-2xl border border-rose-500/40 bg-gradient-to-b from-rose-500/[0.12] to-rose-500/[0.04] p-4 shadow-[0_0_40px_-12px_rgba(244,63,94,0.5)]">
        <div className="flex flex-wrap items-center gap-2">
          <ShieldAlert className="h-5 w-5 text-rose-300" />
          <span className="font-semibold text-rose-200">Blocked by {guardLabel(res)} guard</span>
          <span className="text-rose-300/60">·</span>
          <span className="inline-flex items-center gap-1 font-semibold text-emerald-300"><Coins className="h-4 w-4" /> {guardLabel(res) === 'jev' ? '0 Gemini tokens' : 'answer call skipped'}</span>
          <Badge tone="rose" className="ml-auto">{verdictText[res.verdict] ?? res.verdict}</Badge>
        </div>
        <div className="md mt-3"><ReactMarkdown>{res.answer}</ReactMarkdown></div>
        {res.meta?.guard?.reason && <div className="mt-2 rounded-lg bg-black/25 px-3 py-2 font-mono text-[11px] text-rose-200/80">{guardLabel(res)}: {res.meta.guard.reason}</div>}
        <div className="mt-2 text-xs text-slate-500">The guard stopped this before the answer call to Gemini ({res.meta?.guard?.latency_ms ?? '-'} ms).</div>
        <PipelineTimeline res={res} />
      </div>
    );
  }

  const partial = res.badge === 'partial_data';
  return (
    <div className={cx('animate-fade-up rounded-2xl border p-4', partial ? 'border-amber-500/30 bg-amber-500/[0.04]' : 'border-white/[0.08] bg-white/[0.035]')}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-emerald-400/15 text-emerald-300"><Sparkles className="h-3.5 w-3.5" /></span>
        <AnswerBadge res={res} />
        {res.intent && <Badge tone="slate">{res.intent.replace(/_/g, ' ')}</Badge>}
        <span className="ml-auto flex items-center gap-1 text-[11px] text-slate-500"><Timer className="h-3 w-3" />{res.meta?.total_ms ?? 0} ms</span>
      </div>

      <div className="md"><ReactMarkdown>{res.answer}</ReactMarkdown></div>

      {res.charts?.map((c, i) =>
        c.type === 'category_bar' ? (
          <div key={i} className="mt-3 rounded-xl border border-white/[0.06] bg-black/20 p-3">
            <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{c.title}</div>
            <div className="space-y-1.5">
              {(() => {
                const max = Math.max(1, ...c.data.map((d) => d.amount_usd));
                return c.data.filter((d) => d.amount_usd > 0).map((d) => {
                  const hl = c.highlight?.includes(d.category);
                  return (
                    <div key={d.category} className={cx('flex items-center gap-2 text-xs', hl ? 'text-white' : 'text-slate-500')}>
                      <span className="w-24 truncate">{d.category}</span>
                      <div className="h-2 flex-1 overflow-hidden rounded-full bg-white/[0.06]">
                        <div className="h-full rounded-full transition-all duration-700" style={{ width: `${(d.amount_usd / max) * 100}%`, background: catColor(d.category), opacity: hl ? 1 : 0.4 }} />
                      </div>
                      <span className="w-20 text-right tabular-nums">{usd(d.amount_usd)}</span>
                      <span className="w-12 text-right tabular-nums">{pct(d.share_pct, 0)}</span>
                    </div>
                  );
                });
              })()}
            </div>
          </div>
        ) : null,
      )}

      {res.suggested_actions?.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {res.suggested_actions.map((a, i) => (
            <button key={i} className={cx('btn btn-sm', a.action === 'reconcile_now' && 'border-amber-400/40 text-amber-200')} onClick={() => doAction(a)}>
              {a.action === 'reconcile_now' ? <RefreshCw className="h-3.5 w-3.5" /> : a.action === 'set_budget' ? <Wallet className="h-3.5 w-3.5" /> : <ArrowRight className="h-3.5 w-3.5" />}
              {a.label}
            </button>
          ))}
        </div>
      )}

      {res.numbers_used?.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
          <span>numbers used:</span>
          {res.numbers_used.slice(0, 8).map((n, i) => (
            <span key={i} className="rounded bg-white/[0.05] px-1.5 py-0.5 font-mono text-slate-300" title={n.label}>{n.label}={Number.isInteger(n.value) ? n.value : n.value.toFixed(2)}</span>
          ))}
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-white/[0.06] pt-2.5 text-[11px] text-slate-500">
        <span className="inline-flex items-center gap-1"><Lock className="h-3 w-3" /> {guardLabel(res)}: <b className="text-slate-300">{res.meta?.guard?.verdict}</b> {res.meta?.guard?.latency_ms != null && `${res.meta.guard.latency_ms} ms`}</span>
        {g && g.calls > 0 && (
          <>
            <span className="inline-flex items-center gap-1"><Cpu className="h-3 w-3" /> {g.model}</span>
            <span>{g.tokens_in} in / {g.tokens_out} out tokens</span>
            <span className="inline-flex items-center gap-1"><Coins className="h-3 w-3" /> <b className="text-emerald-300">{usdTiny(g.cost_usd)}</b></span>
            <span className="inline-flex items-center gap-1"><Gauge className="h-3 w-3" /> {g.latency_ms} ms</span>
          </>
        )}
        {res.factcheck && <span>{res.factcheck.checked.length} numbers checked · {res.factcheck.attempts} attempt{res.factcheck.attempts > 1 ? 's' : ''}</span>}
      </div>
      <PipelineTimeline res={res} defaultOpen={defaultTimelineOpen} />
    </div>
  );
}
