import { useEffect, useState } from 'react';
import { AlertTriangle, ArrowRight, BadgeCheck, CheckCircle2, Clock, Coins, Cpu, FileText, History, Sparkles, XCircle } from 'lucide-react';
import { api, errorMessage, type Insight } from '../api';
import { useApp, useFetch } from '../state';
import { useReconcileNow } from '../components/TrustMeter';
import { Badge, Card, EmptyState, ErrorNote, PageHeader, SectionTitle, Segmented, Skeleton, Spinner } from '../components/ui';
import { cx, relTime, usd, usdTiny } from '../utils';

const STEPS = ['Trust check', 'Verified aggregates', 'Gemini', 'Fact-check'];

function Generating() {
  const [i, setI] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setI((x) => Math.min(x + 1, STEPS.length - 1)), 700);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="flex flex-wrap items-center gap-2">
      {STEPS.map((s, idx) => (
        <span key={s} className={cx('inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition', idx < i ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300' : idx === i ? 'border-sky-400/40 bg-sky-400/10 text-sky-200' : 'border-white/10 text-slate-600')}>
          {idx === i ? <Spinner className="h-3 w-3" /> : idx < i ? <CheckCircle2 className="h-3 w-3" /> : null}
          {s}
        </span>
      ))}
    </div>
  );
}

function InsightView({ ins }: { ins: Insight }) {
  const rec = useReconcileNow();
  const fc = ins.factcheck;
  return (
    <div className="animate-fade-up">
      {ins.warning && (
        <div className="mb-4 flex items-start justify-between gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
          <span className="flex gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />{ins.warning}</span>
          <button className="btn btn-sm shrink-0" onClick={rec.run} disabled={rec.busy}>{rec.busy ? <Spinner /> : null} Reconcile now</button>
        </div>
      )}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h3 className="text-xl font-semibold text-white">{ins.title}</h3>
        <div className="flex gap-2">
          {ins.verified ? <Badge tone="emerald" icon={<BadgeCheck className="h-3.5 w-3.5" />} className="!text-xs">Verified</Badge> : <Badge tone="amber" className="!text-xs">Unverified</Badge>}
          {ins.completeness.status !== 'complete' && <Badge tone="amber" className="!text-xs">partial data</Badge>}
          {fc?.used_fallback && <Badge tone="violet" icon={<FileText className="h-3 w-3" />}>template</Badge>}
        </div>
      </div>
      <p className="mt-2 text-[15px] leading-relaxed text-slate-300">{ins.text}</p>
      <div className="mt-2 text-xs text-slate-500">{ins.window_days}-day window ending {ins.as_of} · generated {relTime(ins.created_at)}</div>

      <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-xl border border-white/[0.07] bg-black/20 p-4">
          <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Fact-check details</div>
          <div className="mb-2 flex flex-wrap gap-2 text-xs text-slate-400">
            <span>attempts: <b className="text-slate-200">{fc?.attempts}</b></span>
            <span>fallback: <b className="text-slate-200">{fc?.used_fallback ? 'yes' : 'no'}</b></span>
          </div>
          <ul className="max-h-40 space-y-1 overflow-auto pr-1">
            {fc?.checked.map((c, i) => (
              <li key={i} className="flex items-center gap-2 text-xs">
                {c.ok ? <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" /> : <XCircle className="h-3.5 w-3.5 text-rose-400" />}
                <span className="w-9 text-slate-500">{c.kind}</span>
                <span className="font-mono text-slate-200">{c.kind === 'usd' ? usd(c.value) : `${c.value}%`}</span>
                <span className="text-slate-500">{c.ok ? 'found in ledger aggregates' : 'NOT in aggregates'}</span>
              </li>
            ))}
            {!fc?.checked.length && <li className="text-xs text-slate-500">no numbers to check</li>}
          </ul>
          {fc?.mismatches?.length > 0 && <div className="mt-2 rounded-lg bg-rose-500/10 p-2 font-mono text-[11px] text-rose-200">{JSON.stringify(fc.mismatches)}</div>}
        </div>
        <div className="rounded-xl border border-white/[0.07] bg-black/20 p-4">
          <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Model usage</div>
          <div className="grid grid-cols-2 gap-2 text-xs">
            <Usage icon={<Cpu className="h-3.5 w-3.5" />} label="model" value={ins.model} />
            <Usage icon={<Clock className="h-3.5 w-3.5" />} label="latency" value={`${ins.latency_ms} ms`} />
            <Usage label="tokens in" value={String(ins.tokens_in)} />
            <Usage label="tokens out" value={String(ins.tokens_out)} />
            <Usage icon={<Coins className="h-3.5 w-3.5" />} label="cost" value={usdTiny(ins.cost_usd)} highlight />
            <Usage label="data trust" value={`${ins.completeness.status} · ${ins.completeness.score}`} />
          </div>
        </div>
      </div>

      {ins.timeline && ins.timeline.length > 0 && (
        <div className="mt-4 rounded-xl border border-white/[0.07] bg-black/20 p-4">
          <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Pipeline timeline</div>
          <ol className="space-y-1 font-mono text-[11px]">
            {ins.timeline.map((t, i) => (
              <li key={i} className="flex gap-2 text-slate-400">
                <span className={cx('w-14 shrink-0 text-right tabular-nums', t.status === 'ok' ? 'text-emerald-400' : t.status === 'warn' ? 'text-amber-300' : 'text-rose-300')}>+{t.at_ms}ms</span>
                <span className="w-44 shrink-0 text-slate-300">{t.step}</span>
                <span className="min-w-0 flex-1 truncate" title={t.message}>{t.message}</span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}

function Usage({ icon, label, value, highlight }: { icon?: JSX.Element; label: string; value: string; highlight?: boolean }) {
  return (
    <div className="rounded-lg bg-white/[0.04] px-2.5 py-2">
      <div className="flex items-center gap-1 text-[10px] uppercase tracking-wide text-slate-500">{icon}{label}</div>
      <div className={cx('mt-0.5 truncate font-semibold tabular-nums', highlight ? 'text-emerald-300' : 'text-slate-100')}>{value}</div>
    </div>
  );
}

export default function Insights() {
  const { userId, toast, dataVersion, bump } = useApp();
  const [days, setDays] = useState(14);
  const [busy, setBusy] = useState(false);
  const [current, setCurrent] = useState<Insight | null>(null);

  const history = useFetch(() => api.insights(userId, 20), [userId, dataVersion], userId);
  const pocket = useFetch(() => api.pocketInsights(userId), [userId, dataVersion], userId);

  useEffect(() => setCurrent(null), [userId]);

  const generate = async () => {
    setBusy(true);
    try {
      const ins = await api.generateInsight(userId, days);
      setCurrent(ins);
      toast(ins.verified
        ? { tone: 'success', title: 'Insight verified', text: `${ins.factcheck.checked.length} numbers matched the ledger (attempt ${ins.factcheck.attempts}).` }
        : { tone: 'warn', title: 'Insight generated with caveats', text: ins.warning ?? undefined });
      bump();
      history.reload();
    } catch (e) {
      toast({ tone: 'error', title: 'Could not generate insight', text: errorMessage(e) });
    } finally {
      setBusy(false);
    }
  };

  const shown = current ?? history.data?.insights[0] ?? null;

  return (
    <div>
      <PageHeader
        title="AI Insights"
        subtitle="Push insights over the same Trusted Ledger: Gemini only receives verified aggregates, and every $ and % in its text is fact-checked before it reaches you."
      />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className="space-y-4 xl:col-span-7">
          <Card className="p-5">
            <SectionTitle
              title="Generate"
              icon={<Sparkles className="h-4 w-4" />}
              right={
                <div className="flex items-center gap-3">
                  <Segmented value={days} onChange={setDays} options={[{ value: 7, label: '7d' }, { value: 14, label: '14d' }, { value: 30, label: '30d' }]} />
                  <button className="btn btn-primary" onClick={generate} disabled={busy}>{busy ? <Spinner /> : <Sparkles className="h-4 w-4" />} Generate insight</button>
                </div>
              }
            />
            {busy ? <Generating /> : <p className="text-sm text-slate-400">Runs: trust check → verified aggregates → Gemini → fact-check. Takes a second or two with the real model.</p>}
          </Card>

          <Card className="p-6">
            {history.error && <ErrorNote error={history.error} onRetry={history.reload} />}
            {!shown && history.loading ? (
              <div className="space-y-3"><Skeleton className="h-6 w-1/2" /><Skeleton className="h-16" /><Skeleton className="h-32" /></div>
            ) : shown ? (
              <InsightView ins={shown} key={shown.id} />
            ) : (
              <EmptyState icon={<Sparkles className="h-8 w-8" />} title="No insight yet" text="Generate the first one for this user." />
            )}
          </Card>
        </div>

        <div className="space-y-4 xl:col-span-5">
          <Card className="p-5">
            <SectionTitle title="Original Pocket insight vs verified" icon={<ArrowRight className="h-4 w-4" />} />
            {!pocket.data ? (
              <Skeleton className="h-32" />
            ) : pocket.data.insights.length === 0 ? (
              <p className="text-sm text-slate-400">No original Pocket insights for this user.</p>
            ) : (
              <ul className="space-y-3">
                {pocket.data.insights.map((p) => (
                  <li key={p.insight_id} className={cx('rounded-xl border p-3.5', p.matches ? 'border-white/[0.07] bg-white/[0.03]' : 'border-rose-500/30 bg-rose-500/[0.06]')}>
                    <div className="flex items-center justify-between text-xs text-slate-500">
                      <span className="font-mono">{p.insight_id} · {p.generated_date} · {p.window_days}d{p.category ? ` · ${p.category}` : ''}</span>
                      {p.matches ? <Badge tone="emerald">matches</Badge> : <Badge tone="rose">wrong number</Badge>}
                    </div>
                    <div className="mt-2 flex items-center gap-3">
                      <div>
                        <div className="text-[10px] uppercase tracking-wide text-slate-500">Pocket said</div>
                        <div className={cx('text-xl font-bold tabular-nums', p.matches ? 'text-white' : 'text-rose-300 line-through decoration-rose-400/60')}>{usd(p.claimed_amount_usd)}</div>
                      </div>
                      <ArrowRight className="h-4 w-4 text-slate-600" />
                      <div>
                        <div className="text-[10px] uppercase tracking-wide text-slate-500">Verified</div>
                        <div className="text-xl font-bold tabular-nums text-emerald-300">{usd(p.verified_amount_usd)}</div>
                      </div>
                      {!p.matches && <div className="ml-auto text-right text-xs text-slate-400">off by<br /><b className="text-rose-300">{usd(Math.abs(p.difference_usd))}</b></div>}
                    </div>
                    <p className="mt-2 text-xs leading-relaxed text-slate-400">{p.explanation}</p>
                    <p className="mt-1 text-[11px] italic text-slate-600">"{p.text}"</p>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card className="p-5">
            <SectionTitle title="History" icon={<History className="h-4 w-4" />} />
            {!history.data ? (
              <Skeleton className="h-24" />
            ) : history.data.insights.length === 0 ? (
              <p className="text-sm text-slate-400">Nothing generated yet.</p>
            ) : (
              <ul className="space-y-1.5">
                {history.data.insights.map((h) => (
                  <li key={h.id}>
                    <button onClick={() => setCurrent(h)} className={cx('flex w-full items-center gap-3 rounded-xl border px-3 py-2.5 text-left transition hover:bg-white/[0.06]', shown?.id === h.id ? 'border-emerald-400/30 bg-emerald-400/[0.05]' : 'border-white/[0.06]')}>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium text-white">{h.title}</span>
                        <span className="block text-[11px] text-slate-500">{relTime(h.created_at)} · {h.window_days}d · {h.tokens_in + h.tokens_out} tokens · {usdTiny(h.cost_usd)}</span>
                      </span>
                      {h.verified ? <BadgeCheck className="h-4 w-4 shrink-0 text-emerald-400" /> : <AlertTriangle className="h-4 w-4 shrink-0 text-amber-300" />}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
