import { useEffect, type HTMLAttributes, type ReactNode } from 'react';
import { Loader2, X } from 'lucide-react';
import { cx, toneClasses, type Tone } from '../utils';

export function Card({ className, children, ...rest }: { className?: string; children: ReactNode } & HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={cx('card', className)} {...rest}>
      {children}
    </div>
  );
}

export function SectionTitle({ icon, title, right }: { icon?: ReactNode; title: string; right?: ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between gap-3">
      <div className="flex items-center gap-2">
        {icon && <span className="text-slate-500">{icon}</span>}
        <h3 className="h-section">{title}</h3>
      </div>
      {right}
    </div>
  );
}

export function Badge({ tone = 'slate', children, icon, className, title }: { tone?: Tone; children: ReactNode; icon?: ReactNode; className?: string; title?: string }) {
  const t = toneClasses[tone];
  return (
    <span title={title} className={cx('chip', t.text, t.bg, t.border, className)}>
      {icon}
      {children}
    </span>
  );
}

export function Dot({ tone = 'slate', pulse }: { tone?: Tone; pulse?: boolean }) {
  return <span className={cx('inline-block h-2 w-2 rounded-full', toneClasses[tone].dot, pulse && 'animate-pulse-dot')} />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx('skeleton', className)} />;
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx('h-4 w-4 animate-spin', className)} />;
}

export function PageHeader({ title, subtitle, right }: { title: string; subtitle?: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-[26px] font-bold tracking-tight text-white">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-sm text-slate-400">{subtitle}</p>}
      </div>
      {right}
    </div>
  );
}

export function Modal({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={onClose} />
      <div className="card relative w-full max-w-md animate-fade-up !bg-ink-850 p-6">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-white">{title}</h2>
          <button className="rounded-lg p-1 text-slate-400 hover:bg-white/10 hover:text-white" onClick={onClose} aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Toggle({ checked, onChange, disabled }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cx(
        'relative h-6 w-11 shrink-0 rounded-full border transition disabled:opacity-50',
        checked ? 'border-emerald-400/50 bg-emerald-500/80' : 'border-white/15 bg-white/10',
      )}
    >
      <span className={cx('absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all', checked ? 'left-[22px]' : 'left-0.5')} />
    </button>
  );
}

export function Segmented<T extends string | number>({ value, onChange, options }: { value: T; onChange: (v: T) => void; options: { value: T; label: string }[] }) {
  return (
    <div className="inline-flex rounded-xl border border-white/10 bg-ink-900/60 p-0.5">
      {options.map((o) => (
        <button
          key={String(o.value)}
          onClick={() => onChange(o.value)}
          className={cx(
            'rounded-lg px-3 py-1 text-xs font-medium transition',
            o.value === value ? 'bg-white/10 text-white shadow-inner' : 'text-slate-400 hover:text-slate-200',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function EmptyState({ icon, title, text, action }: { icon?: ReactNode; title: string; text?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
      {icon && <div className="text-slate-500">{icon}</div>}
      <div className="text-sm font-semibold text-slate-200">{title}</div>
      {text && <div className="max-w-md text-sm text-slate-400">{text}</div>}
      {action}
    </div>
  );
}

export function DisabledFeature({ name, reason }: { name: string; reason?: string }) {
  return (
    <Card className="mx-auto mt-10 max-w-xl p-8 text-center">
      <div className="text-lg font-semibold text-white">{name} is switched off</div>
      <p className="mt-2 text-sm text-slate-400">
        The AI features only run when their keys are configured. The Trusted Ledger itself (dedup, reconciliation, categories) keeps working.
      </p>
      {reason && <p className="mt-3 rounded-lg bg-white/5 p-3 font-mono text-xs text-slate-300">{reason}</p>}
    </Card>
  );
}

export function ErrorNote({ error, onRetry }: { error: string; onRetry?: () => void }) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
      <span>{error}</span>
      {onRetry && (
        <button className="btn btn-sm" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}
