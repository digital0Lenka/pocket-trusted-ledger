import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, ArrowRight, BadgeCheck, Ban, Check, ChevronDown, FlaskConical, Play, X } from 'lucide-react';
import { api, errorMessage, type TestCaseInfo, type TestRun } from '../api';
import { useApp, useFetch } from '../state';
import { AnswerBubble } from '../components/ChatAnswer';
import { Badge, Card, ErrorNote, PageHeader, Skeleton, Spinner } from '../components/ui';
import { cx, usd } from '../utils';

type RunState = { state: 'idle' | 'running' | 'done' | 'error'; result?: TestRun; error?: string };

const RUN_STEPS = ['Resetting this user to seeded state', 'Driving the bank chaos API', 'Webhooks, dedup, reconciliation', 'Collecting pipeline events', 'Verifying checks'];

function RunningSteps() {
  const [i, setI] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setI((x) => Math.min(x + 1, RUN_STEPS.length - 1)), 900);
    return () => clearInterval(t);
  }, []);
  return (
    <ul className="space-y-1.5 px-5 py-4">
      {RUN_STEPS.map((s, idx) => (
        <li key={s} className={cx('flex items-center gap-2 text-sm transition', idx < i ? 'text-emerald-300' : idx === i ? 'text-sky-200' : 'text-slate-600')}>
          {idx < i ? <Check className="h-4 w-4" /> : idx === i ? <Spinner /> : <span className="h-4 w-4" />}
          {s}
        </li>
      ))}
    </ul>
  );
}

const levelColor = (l: string) => (l === 'error' ? 'text-rose-300' : l === 'warn' ? 'text-amber-300' : 'text-slate-300');

function InsightMini({ ins, label }: { ins: any; label: string }) {
  return (
    <div className="rounded-xl border border-white/[0.08] bg-black/20 p-3">
      <div className="mb-1 flex items-center justify-between gap-2">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{label}</span>
        {ins.verified ? <Badge tone="emerald" icon={<BadgeCheck className="h-3 w-3" />}>verified</Badge> : <Badge tone="amber">unverified</Badge>}
      </div>
      {ins.warning && <div className="mb-2 flex gap-2 rounded-lg bg-amber-500/10 px-2.5 py-2 text-xs text-amber-100"><AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-300" />{ins.warning}</div>}
      <div className="text-sm font-semibold text-white">{ins.title}</div>
      <div className="mt-0.5 text-xs leading-relaxed text-slate-300">{ins.text}</div>
    </div>
  );
}

function Compare({ claimed, verified, extra }: { claimed: number; verified: number; extra?: string }) {
  const diff = claimed - verified;
  const wrong = Math.abs(diff) >= 0.005;
  return (
    <div className={cx('rounded-xl border p-3.5', wrong ? 'border-rose-500/30 bg-rose-500/[0.06]' : 'border-emerald-500/30 bg-emerald-500/[0.06]')}>
      <div className="flex items-center gap-3">
        <div>
          <div className="text-[10px] uppercase tracking-wide text-slate-500">Pocket said</div>
          <div className={cx('text-2xl font-bold tabular-nums', wrong ? 'text-rose-300 line-through decoration-rose-400/60' : 'text-white')}>{usd(claimed)}</div>
        </div>
        <ArrowRight className="h-5 w-5 text-slate-500" />
        <div>
          <div className="text-[10px] uppercase tracking-wide text-slate-500">Verified</div>
          <div className="text-2xl font-bold tabular-nums text-emerald-300">{usd(verified)}</div>
        </div>
        <div className="ml-auto text-right text-xs">
          {wrong ? <><div className="text-slate-500">{diff > 0 ? 'overstated by' : 'understated by'}</div><div className="font-semibold text-rose-300">{usd(Math.abs(diff))}</div></> : <Badge tone="emerald">identical</Badge>}
        </div>
      </div>
      {extra && <div className="mt-1.5 text-[11px] text-slate-500">{extra}</div>}
    </div>
  );
}

function OutputView({ out }: { out: Record<string, any> }) {
  const claimed = out?.pocket_original?.claimed_usd ?? out?.pocket_original?.claimed_amount_usd;
  const verified = out?.verified?.amount_usd;
  const scalars: [string, any][] = [];
  const blocks: JSX.Element[] = [];
  Object.entries(out || {}).forEach(([k, v]) => {
    if (k === 'pocket_original' || k === 'verified') return;
    if (v && typeof v === 'object' && !Array.isArray(v) && typeof (v as any).answer === 'string') {
      blocks.push(<div key={k}><div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{k.replace(/_/g, ' ')}</div><AnswerBubble res={v as any} /></div>);
    } else if (v && typeof v === 'object' && !Array.isArray(v) && 'text' in (v as any) && 'factcheck' in (v as any)) {
      blocks.push(<InsightMini key={k} ins={v} label={k.replace(/_/g, ' ')} />);
    } else if (v && typeof v === 'object' && !Array.isArray(v) && (v as any).skipped) {
      blocks.push(<div key={k} className="text-xs text-slate-500">{k}: skipped ({(v as any).skipped})</div>);
    } else if (v === null || ['string', 'number', 'boolean'].includes(typeof v)) {
      scalars.push([k, v]);
    }
  });
  return (
    <div className="space-y-3">
      {typeof claimed === 'number' && typeof verified === 'number' && (
        <Compare claimed={claimed} verified={verified} extra={out.verified?.as_of ? `${out.verified.window_days ?? ''}-day window as of ${out.verified.as_of}` : undefined} />
      )}
      {blocks}
      {scalars.length > 0 && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
          {scalars.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="text-slate-500">{k.replace(/_/g, ' ')}</dt>
              <dd className="break-words font-mono text-slate-200">{typeof v === 'number' && k.includes('usd') ? usd(v) : String(v)}</dd>
            </div>
          ))}
        </dl>
      )}
      <details className="text-xs text-slate-500">
        <summary className="cursor-pointer select-none hover:text-slate-300">Raw output JSON</summary>
        <pre className="mt-2 max-h-72 overflow-auto rounded-lg bg-black/40 p-2.5 text-[11px] text-slate-400">{JSON.stringify(out, null, 2)}</pre>
      </details>
    </div>
  );
}

function Revealed({ r }: { r: TestRun }) {
  const input = r.input || {};
  const proc = r.processing || [];
  const checks = r.checks || [];
  const N = proc.length;
  const total = 1 + N + 1 + checks.length;
  const [shown, setShown] = useState(0);
  useEffect(() => {
    setShown(0);
    const dt = Math.min(280, Math.max(50, 3200 / total));
    const t = setInterval(() => setShown((s) => (s >= total ? s : s + 1)), dt);
    return () => clearInterval(t);
  }, [r, total]);

  const procCount = Math.min(Math.max(shown - 1, 0), N);
  const outVisible = shown >= N + 2;
  const checkCount = Math.max(shown - (N + 2), 0);
  const raw: any[] = input.raw_anomaly_events ?? [];
  const pk = input.pocket_insight;
  const scalarInputs = Object.entries(input).filter(([k, v]) => !['description', 'pocket_insight', 'raw_anomaly_events'].includes(k) && (v === null || ['string', 'number', 'boolean'].includes(typeof v)));

  return (
    <div className="border-t border-white/[0.06] px-5 pb-5 pt-4">
      {r.status === 'skipped' || r.status === 'error' ? (
        <div className="rounded-xl border border-white/10 bg-white/[0.03] px-4 py-3 text-sm text-slate-300">
          {r.status === 'skipped' ? `Skipped: ${r.reason ?? 'feature_disabled'}. Configure the Gemini and jev keys to enable the chat cases.` : `Error: ${r.error}`}
        </div>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 xl:grid-cols-[1fr_auto_1.15fr_auto_1.15fr]">
            {/* INPUT */}
            <div className={cx('min-w-0 transition-all duration-500', shown >= 1 ? 'translate-y-0 opacity-100' : 'translate-y-2 opacity-0')}>
              <div className="mb-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-sky-300">1 · Input</div>
              <div className="space-y-3 rounded-xl border border-white/[0.07] bg-black/20 p-3.5">
                <p className="text-sm leading-relaxed text-slate-300">{input.description}</p>
                {pk && typeof pk === 'object' && typeof pk.claimed_amount_usd === 'number' && (
                  <div className="rounded-lg bg-white/[0.04] p-2.5 text-xs">
                    <div className="font-semibold text-slate-200">Original Pocket insight {pk.insight_id}</div>
                    <div className="mt-0.5 italic text-slate-400">"{pk.text}"</div>
                  </div>
                )}
                {scalarInputs.length > 0 && (
                  <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
                    {scalarInputs.map(([k, v]) => <div key={k} className="contents"><dt className="text-slate-500">{k.replace(/_/g, ' ')}</dt><dd className="break-words text-slate-200">{String(v)}</dd></div>)}
                  </dl>
                )}
                {raw.length > 0 && (
                  <div>
                    <div className="mb-1 text-[10px] uppercase tracking-wide text-slate-500">Raw anomaly rows</div>
                    <ul className="space-y-1">
                      {raw.slice(0, 5).map((e, i) => (
                        <li key={i} className="flex items-center gap-2 text-[11px]">
                          <Badge tone={e.event_type === 'duplicate_transaction' ? 'amber' : e.event_type === 'sync_failed' ? 'rose' : 'violet'}>{String(e.event_type).replace(/_/g, ' ')}</Badge>
                          <span className="truncate text-slate-300">{e.merchant || e.note}</span>
                          {typeof e.amount_usd === 'number' && <span className="ml-auto tabular-nums text-slate-400">{usd(e.amount_usd)}</span>}
                        </li>
                      ))}
                      {raw.length > 5 && <li className="text-[11px] text-slate-600">+{raw.length - 5} more</li>}
                    </ul>
                  </div>
                )}
                {r.actions?.length > 0 && (
                  <div>
                    <div className="mb-1 text-[10px] uppercase tracking-wide text-slate-500">Chaos actions sent</div>
                    <ul className="space-y-1">
                      {r.actions.map((a, i) => (
                        <li key={i} className="rounded bg-white/[0.04] px-2 py-1 font-mono text-[10.5px] text-slate-400">
                          <span className="text-slate-200">{a.call}</span> {a.request ? JSON.stringify(a.request).slice(0, 90) : ''}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </div>

            <ArrowRight className="mt-8 hidden h-5 w-5 self-start text-slate-600 xl:block" />

            {/* PROCESSING */}
            <div className="min-w-0">
              <div className="mb-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-violet-300">2 · Processing</div>
              <div className="max-h-[420px] overflow-auto rounded-xl border border-white/[0.07] bg-black/20 p-2.5">
                {proc.slice(0, procCount).map((p) => (
                  <div key={p.step} className="event-row flex items-start gap-2 px-1.5 py-1 font-mono text-[11.5px]">
                    <span className="w-4 shrink-0 text-center">{p.emoji}</span>
                    <span className={cx('w-[150px] shrink-0 truncate font-semibold', levelColor(p.level))}>{p.type}</span>
                    <span className="min-w-0 flex-1 break-words text-slate-400">{p.message}</span>
                  </div>
                ))}
                {procCount < N && <div className="px-2 py-1 text-slate-600"><Spinner className="h-3 w-3" /></div>}
                {N === 0 && <div className="px-2 py-1 text-xs text-slate-500">no pipeline events recorded</div>}
              </div>
            </div>

            <ArrowRight className="mt-8 hidden h-5 w-5 self-start text-slate-600 xl:block" />

            {/* OUTPUT */}
            <div className={cx('min-w-0 transition-all duration-500', outVisible ? 'translate-y-0 opacity-100' : 'translate-y-2 opacity-0')}>
              <div className="mb-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-emerald-300">3 · Output</div>
              <div className="rounded-xl border border-white/[0.07] bg-black/20 p-3.5">{outVisible && <OutputView out={r.output} />}</div>
            </div>
          </div>

          <div className="mt-4">
            <div className="mb-2 text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-400">Checks</div>
            <ul className="grid grid-cols-1 gap-1.5 md:grid-cols-2">
              {checks.slice(0, checkCount).map((c, i) => (
                <li key={i} className={cx('event-row flex items-center gap-2.5 rounded-lg border px-3 py-1.5 text-xs', c.passed ? 'border-emerald-500/25 bg-emerald-500/[0.06]' : 'border-rose-500/30 bg-rose-500/10')}>
                  {c.passed ? <Check className="h-4 w-4 shrink-0 text-emerald-400" /> : <X className="h-4 w-4 shrink-0 text-rose-400" />}
                  <span className="flex-1 text-slate-200">{c.name}</span>
                  <span className="max-w-[40%] truncate font-mono text-[10.5px] text-slate-500" title={`expected ${JSON.stringify(c.expected)} · actual ${JSON.stringify(c.actual)}`}>{String(c.actual)}</span>
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
    </div>
  );
}

function CaseCard({ tc, run, onRun, disabled, disabledNote }: { tc: TestCaseInfo; run: RunState; onRun: () => void; disabled: boolean; disabledNote?: string }) {
  const [open, setOpen] = useState(true);
  const r = run.result;
  const statusBadge = r
    ? r.status === 'passed' ? <Badge tone="emerald" icon={<Check className="h-3 w-3" />}>passed · {r.checks.length} checks · {(r.duration_ms / 1000).toFixed(1)}s</Badge>
    : r.status === 'failed' ? <Badge tone="rose" icon={<X className="h-3 w-3" />}>failed</Badge>
    : r.status === 'skipped' ? <Badge tone="slate" icon={<Ban className="h-3 w-3" />}>skipped</Badge>
    : <Badge tone="rose">error</Badge>
    : null;
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-4 px-5 py-4">
        <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-400/20 to-sky-400/10 text-sm font-bold uppercase text-emerald-200">{tc.id}</div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-white">{tc.title}</h3>
            <Badge tone="slate">{tc.user_id}</Badge>
            <Badge tone={tc.kind === 'chat' ? 'sky' : 'violet'}>{tc.kind === 'chat' ? 'AI Chat' : 'ledger'}</Badge>
            {statusBadge}
          </div>
          <p className="mt-0.5 text-sm text-slate-400">{tc.summary}</p>
          {disabledNote && <p className="mt-1 text-xs text-amber-300">{disabledNote}</p>}
        </div>
        <div className="flex items-center gap-2">
          {r && <button className="btn btn-sm" onClick={() => setOpen((o) => !o)}><ChevronDown className={cx('h-4 w-4 transition', open && 'rotate-180')} /></button>}
          <button className="btn btn-primary" onClick={onRun} disabled={disabled || run.state === 'running'}>
            {run.state === 'running' ? <Spinner /> : <Play className="h-4 w-4" />} {run.state === 'done' ? 'Run again' : 'Run'}
          </button>
        </div>
      </div>
      {run.state === 'running' && <div className="border-t border-white/[0.06]"><RunningSteps /></div>}
      {run.state === 'error' && <div className="border-t border-white/[0.06] p-4"><ErrorNote error={run.error ?? 'failed'} /></div>}
      {run.state === 'done' && r && open && <Revealed r={r} key={r.duration_ms + r.tc_id + r.processing.length + r.checks.length} />}
    </Card>
  );
}

export default function TestCases() {
  const { features, toast, bump } = useApp();
  const list = useFetch(() => api.testcases(), []);
  const [runs, setRuns] = useState<Record<string, RunState>>({});
  const [all, setAll] = useState(false);
  const stop = useRef(false);

  const runOne = async (id: string) => {
    setRuns((p) => ({ ...p, [id]: { state: 'running' } }));
    try {
      const result = await api.runTestcase(id);
      setRuns((p) => ({ ...p, [id]: { state: 'done', result } }));
      if (result.status === 'failed') toast({ tone: 'error', title: `${result.title} FAILED`, text: result.checks.filter((c) => !c.passed).map((c) => c.name).join(', ') });
      bump();
    } catch (e) {
      setRuns((p) => ({ ...p, [id]: { state: 'error', error: errorMessage(e) } }));
      toast({ tone: 'error', title: `Test case ${id} could not run`, text: errorMessage(e) });
    }
  };

  const runAll = async () => {
    setAll(true);
    stop.current = false;
    for (const tc of list.data?.testcases ?? []) {
      if (stop.current) break;
      if (tc.needs === 'chat' && !features?.chat) continue;
      await runOne(tc.id);
    }
    setAll(false);
  };
  useEffect(() => () => { stop.current = true; }, []);

  const results = Object.values(runs).filter((r) => r.state === 'done').map((r) => r.result!);
  const passed = results.filter((r) => r.status === 'passed').length;

  return (
    <div>
      <PageHeader
        title="Test Cases"
        subtitle="Real Pocket data, real pipeline. Each case drives the mock bank, then shows Input → Processing → Output and compares what the original Pocket insight said with the verified number."
        right={
          <div className="flex items-center gap-3">
            {results.length > 0 && <Badge tone={passed === results.length ? 'emerald' : 'rose'}>{passed}/{results.length} passed</Badge>}
            <button className="btn btn-primary" onClick={runAll} disabled={all || !list.data}>{all ? <Spinner /> : <FlaskConical className="h-4 w-4" />} Run all</button>
          </div>
        }
      />
      {list.error && <ErrorNote error={list.error} onRetry={list.reload} />}
      <div className="space-y-4">
        {!list.data && !list.error && [0, 1, 2].map((i) => <Skeleton key={i} className="h-24" />)}
        {list.data?.testcases.map((tc) => {
          const needsChat = tc.needs === 'chat' && !features?.chat;
          return (
            <CaseCard
              key={tc.id}
              tc={tc}
              run={runs[tc.id] ?? { state: 'idle' }}
              onRun={() => runOne(tc.id)}
              disabled={needsChat || all}
              disabledNote={needsChat ? 'Needs AI Chat (Gemini + jev keys). Disabled in this environment.' : undefined}
            />
          );
        })}
      </div>
    </div>
  );
}
