import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Area, AreaChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ArrowDownRight, ArrowUpRight, BadgeCheck, MessageSquare, Receipt, Sparkles, Tag, TrendingUp, Wallet, AlertTriangle } from 'lucide-react';
import { api } from '../api';
import { useApp, useFetch } from '../state';
import { Badge, Card, ErrorNote, PageHeader, SectionTitle, Segmented, Skeleton } from '../components/ui';
import { TrustMeter, useReconcileNow } from '../components/TrustMeter';
import { catColor, pct, shortDate, usd, cx } from '../utils';

function Kpi({ icon, label, value, sub, tone }: { icon: JSX.Element; label: string; value: string; sub?: JSX.Element | string; tone?: string }) {
  return (
    <Card className="p-5 animate-fade-up">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">{label}</span>
        <span className={cx('rounded-lg bg-white/[0.06] p-1.5', tone ?? 'text-slate-300')}>{icon}</span>
      </div>
      <div className="mt-3 text-[30px] font-bold leading-none tracking-tight text-white tabular-nums">{value}</div>
      {sub && <div className="mt-2 text-xs text-slate-400">{sub}</div>}
    </Card>
  );
}

export default function Dashboard() {
  const { userId, user, features, dataVersion, completeness, setChatPrefill } = useApp();
  const navigate = useNavigate();
  const [days, setDays] = useState(30);
  const rec = useReconcileNow();

  const summary = useFetch(() => api.summary(userId, days), [userId, days, dataVersion], userId + days);
  const trend = useFetch(() => api.trend(userId, days), [userId, days, dataVersion], userId + days);
  const insight = useFetch(
    async () => (features?.insights ? (await api.insights(userId, 1)).insights[0] ?? null : null),
    [userId, features?.insights, dataVersion],
    userId,
  );

  const s = summary.data;
  const pieData = (s?.by_category ?? []).filter((c) => c.amount_usd > 0);
  const ins = insight.data;

  return (
    <div>
      <PageHeader
        title="Dashboard"
        subtitle={
          user ? (
            <>
              Spending for <b className="text-slate-200">{user.user_id}</b>, window ending <b className="text-slate-200">{s?.window.to ?? user.as_of}</b>. Only verified, de-duplicated transactions are counted.
            </>
          ) : undefined
        }
        right={<Segmented value={days} onChange={setDays} options={[{ value: 14, label: '14 days' }, { value: 30, label: '30 days' }, { value: 90, label: '90 days' }]} />}
      />

      {summary.error && <div className="mb-4"><ErrorNote error={summary.error} onRetry={summary.reload} /></div>}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-4">
        {!s ? (
          [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[132px]" />)
        ) : (
          <>
            <Kpi
              icon={<Wallet className="h-4 w-4" />}
              label={`Spend, ${days} days`}
              value={usd(s.total_spend_usd)}
              sub={
                s.change_pct === null ? (
                  'no prior period to compare'
                ) : (
                  <span className="inline-flex items-center gap-1">
                    {s.change_pct >= 0 ? <ArrowUpRight className="h-3.5 w-3.5 text-rose-400" /> : <ArrowDownRight className="h-3.5 w-3.5 text-emerald-400" />}
                    <b className={s.change_pct >= 0 ? 'text-rose-300' : 'text-emerald-300'}>{pct(Math.abs(s.change_pct))}</b> vs previous {days} days ({usd(s.prior.total_spend_usd)})
                  </span>
                )
              }
            />
            <Kpi icon={<Receipt className="h-4 w-4" />} label="Transactions" value={String(s.txn_count)} sub={`${usd(s.avg_daily_usd)} per day on average`} />
            <Kpi
              icon={<TrendingUp className="h-4 w-4" />}
              label="Top category"
              value={s.top_category ?? '-'}
              tone="text-emerald-300"
              sub={s.by_category[0] ? `${usd(s.by_category[0].amount_usd)} · ${pct(s.by_category[0].share_pct)} of spend` : undefined}
            />
            <Kpi
              icon={<BadgeCheck className="h-4 w-4" />}
              label="Excluded duplicates"
              value={usd(s.excluded_duplicates.amount_usd)}
              tone={s.excluded_duplicates.count ? 'text-amber-300' : 'text-emerald-300'}
              sub={s.excluded_duplicates.count ? `${s.excluded_duplicates.count} quarantined, not counted in totals` : 'nothing quarantined'}
            />
          </>
        )}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Card className="p-5 xl:col-span-5">
          <SectionTitle title="Spending by category" icon={<Tag className="h-4 w-4" />} />
          {!s ? (
            <Skeleton className="h-64" />
          ) : pieData.length === 0 ? (
            <div className="py-16 text-center text-sm text-slate-500">No spending in this window.</div>
          ) : (
            <div className="flex items-center gap-4">
              <div className="h-[230px] w-[230px] shrink-0">
                <ResponsiveContainer>
                  <PieChart>
                    <Pie data={pieData} dataKey="amount_usd" nameKey="category" innerRadius={68} outerRadius={104} paddingAngle={2} stroke="none" isAnimationActive>
                      {pieData.map((c) => <Cell key={c.category} fill={catColor(c.category)} />)}
                    </Pie>
                    <Tooltip
                      contentStyle={{ background: '#0b1120', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 12, color: '#e2e8f0' }}
                      formatter={(v: number, n: string) => [usd(v), n]}
                    />
                    <text x="50%" y="48%" textAnchor="middle" className="fill-white" style={{ fontSize: 22, fontWeight: 700 }}>{usd(s.total_spend_usd, 0)}</text>
                    <text x="50%" y="58%" textAnchor="middle" className="fill-slate-500" style={{ fontSize: 10, letterSpacing: 1.5 }}>TOTAL</text>
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <ul className="min-w-0 flex-1 space-y-2">
                {pieData.map((c) => (
                  <li key={c.category} className="flex items-center gap-2 text-sm">
                    <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: catColor(c.category) }} />
                    <span className="flex-1 truncate text-slate-300">{c.category}</span>
                    <span className="tabular-nums text-slate-400">{pct(c.share_pct, 0)}</span>
                    <span className="w-20 text-right font-medium tabular-nums text-white">{usd(c.amount_usd)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>

        <Card className="p-5 xl:col-span-4">
          <SectionTitle title="Daily spend" icon={<TrendingUp className="h-4 w-4" />} />
          {!trend.data ? (
            <Skeleton className="h-64" />
          ) : (
            <div className="h-[250px]">
              <ResponsiveContainer>
                <AreaChart data={trend.data.series} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                  <defs>
                    <linearGradient id="trendFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#34d399" stopOpacity={0.45} />
                      <stop offset="100%" stopColor="#34d399" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
                  <XAxis dataKey="date" tickFormatter={shortDate} tick={{ fill: '#64748b', fontSize: 11 }} axisLine={false} tickLine={false} minTickGap={28} />
                  <YAxis tick={{ fill: '#64748b', fontSize: 11 }} axisLine={false} tickLine={false} tickFormatter={(v) => `$${v}`} />
                  <Tooltip
                    contentStyle={{ background: '#0b1120', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 12, color: '#e2e8f0' }}
                    labelFormatter={shortDate}
                    formatter={(v: number) => [usd(v), 'Spend']}
                  />
                  <Area type="monotone" dataKey="amount_usd" stroke="#34d399" strokeWidth={2.2} fill="url(#trendFill)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card className="p-5 xl:col-span-3">
          <SectionTitle title="Data Trust" icon={<BadgeCheck className="h-4 w-4" />} />
          <TrustMeter c={completeness} />
        </Card>
      </div>

      {(features?.insights || features?.chat) && (
        <Card className="mt-4 overflow-hidden p-0">
          <div className="grid grid-cols-1 xl:grid-cols-[1fr_auto]">
            <div className="p-6">
              <SectionTitle
                title="Latest AI insight"
                icon={<Sparkles className="h-4 w-4" />}
                right={ins && (ins.verified ? <Badge tone="emerald" icon={<BadgeCheck className="h-3 w-3" />}>verified</Badge> : <Badge tone="amber">unverified</Badge>)}
              />
              {insight.loading && !ins ? (
                <Skeleton className="h-24" />
              ) : ins ? (
                <div className="animate-fade-up">
                  {ins.warning && (
                    <div className="mb-3 flex items-start justify-between gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3 text-sm text-amber-100">
                      <span className="flex gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />{ins.warning}</span>
                      <button className="btn btn-sm shrink-0" onClick={rec.run} disabled={rec.busy}>Reconcile now</button>
                    </div>
                  )}
                  <h4 className="text-lg font-semibold text-white">{ins.title}</h4>
                  <p className="mt-1 max-w-3xl text-[15px] leading-relaxed text-slate-300">{ins.text}</p>
                  <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                    <span>{ins.window_days}-day window ending {ins.as_of}</span>
                    <span>·</span>
                    <span>{ins.factcheck?.checked?.length ?? 0} numbers fact-checked</span>
                    <span>·</span>
                    <span>{ins.model}</span>
                  </div>
                </div>
              ) : features?.insights ? (
                <div className="text-sm text-slate-400">
                  No insight yet for this user.{' '}
                  <Link to="/insights" className="font-medium text-emerald-300 hover:underline">Generate one</Link>
                </div>
              ) : (
                <div className="text-sm text-slate-400">AI Insights are switched off. Ask the chat instead.</div>
              )}
            </div>
            {features?.chat && (
              <div className="flex items-center border-t border-white/[0.06] bg-emerald-400/[0.04] p-6 xl:border-l xl:border-t-0">
                <button
                  className="btn btn-primary"
                  onClick={() => {
                    setChatPrefill(ins ? `Tell me more about this insight: "${ins.title}". What should I do about it?` : 'Where does most of my money go?');
                    navigate('/chat');
                  }}
                >
                  <MessageSquare className="h-4 w-4" /> Ask about this
                </button>
              </div>
            )}
          </div>
        </Card>
      )}
    </div>
  );
}
