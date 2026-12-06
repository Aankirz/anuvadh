'use client';

import { useEffect, useRef, useState } from 'react';
import { ChevronRight, Circle, CircleCheck, CornerDownLeft, FileHeart, FileText, LoaderCircle, Package, ShieldAlert, UserRound } from 'lucide-react';
import { AgentOrb } from '@/components/agent-orb';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { labelsOf } from '@/lib/enterprise';
import { cn } from '@/lib/utils';
import { recordAction } from '@/hooks/use-call-session';
import { AgentActivity } from './agent-activity';
import { USE_REPLY_EVENT } from './conversation';
import { CrmReference } from './wrap-up';

const money = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 });
const clock = new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' });
const actionLabel = (labels, kind) => kind === 'refund' ? labels.refund : labels.escalate;
const STATE_LABELS = {
  idle: ['Standing by', 'Advice appears after the customer speaks.'],
  listening: ['Listening', 'Following the conversation.'],
  thinking: ['Thinking', null],
  ready: ['Advice ready', null],
  alert: ['Needs attention', null],
};
const STATUS_NOTES = {
  no_match: 'Nothing in the records or policies matches this turn.',
  error: 'The lookup failed. Ask the customer to repeat, or type what they said.',
};

/** What the orb shows: thinking while a lookup runs, alert for food safety or failures, ready when advice exists. */
export function agentState(lookup, pending, onCall) {
  const status = lookup?.status ?? 'idle';
  if (status === 'loading' || pending) return 'thinking';
  if (status === 'error' || lookup?.intent === 'FOOD_SAFETY') return 'alert';
  if (status === 'ready' && lookup.suggestion) return 'ready';
  return onCall ? 'listening' : 'idle';
}

function AgentHeader({ state, mode, streams }) {
  const [title, detail] = STATE_LABELS[state];
  return <div className="relative flex items-center gap-3 border-b px-5 py-3">
    <div className="relative -my-2 -ml-2 size-20 shrink-0">
      <AgentOrb state={state} streams={streams} className="size-20" />
    </div>
    <div className="min-w-0">
      <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Agent</p>
      <h2 className="text-lg font-semibold tracking-tight" aria-live="polite">{title}</h2>
      {detail && <p className="text-sm text-muted-foreground">{detail}</p>}
    </div>
    <span className="ml-auto self-start rounded-full border px-2 py-0.5 font-mono text-[0.6875rem] text-muted-foreground">
      {mode === 'cloud' ? 'Gemini' : 'Simulated'}
    </span>
  </div>;
}

/** Advice for one turn. A new turn's advice settles in; stale advice dims while the next lookup runs. */
function NextStep({ lookup, state, stale }) {
  return <section aria-labelledby="next-step" aria-busy={stale}
    className={cn('flex flex-col gap-3 animate-advice-in transition-opacity duration-300', stale && 'opacity-55')}>
    <h3 id="next-step" className={cn('flex items-center gap-1.5 text-xs font-medium uppercase tracking-wider',
      state === 'alert' ? 'text-destructive' : 'text-muted-foreground')}>
      {state === 'alert' && <ShieldAlert className="size-3.5" />}
      {lookup.decision ? 'Recommended action' : 'What to check'}
    </h3>
    <p className="text-[1.0625rem] font-medium leading-snug text-balance">{lookup.suggestion}</p>
    {lookup.reply_draft && <div className="group rounded-xl bg-muted/70 p-4">
      <p className="text-xs text-muted-foreground">Suggested reply</p>
      <p className="mt-1 text-sm leading-relaxed">“{lookup.reply_draft}”</p>
      <Button variant="outline" size="xs" className="mt-3"
        onClick={() => window.dispatchEvent(new CustomEvent(USE_REPLY_EVENT, { detail: lookup.reply_draft }))}>
        <CornerDownLeft />Use reply
      </Button>
    </div>}
  </section>;
}

function ActionConfirm({ action, call, labels, onDone, onCancel }) {
  const [delivery, setDelivery] = useState(false);
  const [payment, setPayment] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const refund = action.kind === 'refund';

  async function confirm(event) {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      await recordAction(call, {
        kind: action.kind, order_id: action.order_id, turn_id: action.turnId,
        delivery_verified: delivery, payment_verified: payment,
      });
      await onDone();
    } catch (problem) {
      setError(problem.message);
      setSaving(false);
    }
  }

  return <form onSubmit={confirm} className="mt-3 flex flex-col gap-3 rounded-xl border p-4 animate-caption-in">
    <p className="text-sm"><span className="font-medium">{actionLabel(labels, action.kind)}</span>
      <span className="text-muted-foreground"> · {action.order_id}{refund && ' · ' + money.format(action.amount_inr)}</span></p>
    {refund && <div className="flex flex-col gap-2.5">
      <Label className="font-normal"><Checkbox checked={delivery} onCheckedChange={value => setDelivery(value === true)} />{labels.refund_checks[0]}</Label>
      <Label className="font-normal"><Checkbox checked={payment} onCheckedChange={value => setPayment(value === true)} />{labels.refund_checks[1]}</Label>
    </div>}
    <div className="flex gap-2">
      <Button size="sm" disabled={saving || (refund && !(delivery && payment))}>
        {saving && <LoaderCircle className="animate-spin" />}Confirm
      </Button>
      <Button size="sm" variant="ghost" type="button" disabled={saving} onClick={onCancel}>Cancel</Button>
    </div>
    <p className="text-xs text-muted-foreground">Saved as a demo case record.</p>
    {error && <p className="text-xs text-destructive" role="alert">{error}</p>}
  </form>;
}

function CaseActions({ lookup, call, pending, records, labels, onRecorded }) {
  const [choice, setChoice] = useState(null);
  const current = choice?.turnId === lookup?.turn_id && !pending ? choice : null;
  const actions = lookup?.available_actions ?? [];
  if (!actions.length && !records?.length) return null;
  return <section aria-labelledby="case-actions" className="flex flex-col gap-3">
    <h3 id="case-actions" className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Case</h3>
    {actions.length > 0 && <div>
      <div className="flex flex-wrap gap-2">{actions.map(action =>
        <Button key={action.kind} size="sm" variant={current?.kind === action.kind ? 'secondary' : 'outline'} disabled={pending}
          onClick={() => setChoice({ ...action, turnId: lookup.turn_id })}>{actionLabel(labels, action.kind)}</Button>)}
      </div>
      {current && <ActionConfirm key={current.kind} action={current} call={call} labels={labels}
        onCancel={() => setChoice(null)} onDone={async () => { setChoice(null); await onRecorded(); }} />}
    </div>}
    {records?.length > 0 && <ul className="flex flex-col divide-y rounded-xl border">
      {records.map(item => <li key={item.id} className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-sm">
        <span className="flex items-center gap-2">
          <span className={cn('size-1.5 rounded-full', item.kind === 'refund' ? 'bg-warning' : 'bg-info')} />
          {item.kind === 'refund' ? labels.refund_done : 'Escalation open'}
        </span>
        <span className="flex flex-col items-end font-mono text-xs text-muted-foreground">
          {item.id}<CrmReference record={item} />
        </span>
      </li>)}
    </ul>}
  </section>;
}

function Fact({ label, children }) {
  return <div className="flex justify-between gap-4 py-1.5 text-sm">
    <dt className="text-muted-foreground">{label}</dt><dd className="text-right font-medium tabular-nums">{children}</dd>
  </div>;
}

const shortDate = new Intl.DateTimeFormat('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });

/** A health insurance claim: what was billed and paid, and the hospital records the agent read. */
function ClaimFacts({ data }) {
  const { claim } = data;
  return <>
    <p className="flex items-center gap-2 text-sm font-medium"><FileHeart className="size-4 text-muted-foreground" />{data.item}
      <span className="ml-auto font-mono text-xs font-normal text-muted-foreground">#{data.id}</span></p>
    <dl className="mt-1.5">
      <Fact label="Status">{data.status}</Fact>
      <Fact label="Billed">{money.format(data.amount_inr)}</Fact>
      <Fact label="Paid">{money.format(claim.paid_inr)}</Fact>
      <Fact label="Hospital">{claim.hospital}</Fact>
      <Fact label="Policy">{claim.policy_id} · since {shortDate.format(new Date(claim.policy_start))}</Fact>
    </dl>
    {claim.hospital_records?.length > 0 && <details className="group mt-2">
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded-md text-sm text-muted-foreground outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 [&::-webkit-details-marker]:hidden">
        Hospital records ({claim.hospital_records.length})
        <ChevronRight className="ml-auto size-4 transition-transform group-open:rotate-90" />
      </summary>
      <ul className="mt-2 flex list-disc flex-col gap-1 pl-5 text-sm text-muted-foreground">
        {claim.hospital_records.map(line => <li key={line}>{line}</li>)}
      </ul>
    </details>}
  </>;
}

/** The money that can still come back on this claim: cuts against the rules and bills never claimed. */
function Recovery({ money: audit }) {
  if (!audit?.recoverable_inr) return null;
  const rows = [
    ...audit.wrong_cuts.map(cut => ({ key: cut.head, label: cut.head, tag: 'Wrong cut', amount: cut.back_inr, tone: 'bg-destructive' })),
    ...audit.extras.map(bill => ({ key: bill.item, label: bill.item, tag: 'Not claimed', amount: bill.back_inr, tone: 'bg-warning' })),
  ];
  const paidShare = Math.round(100 * audit.paid_inr / audit.billed_inr);
  const backShare = Math.min(100 - paidShare, Math.round(100 * audit.recoverable_inr / audit.billed_inr));
  return <section aria-labelledby="recovery" className="flex flex-col gap-3 rounded-xl border bg-background p-4 shadow-xs animate-advice-in">
    <div className="flex items-baseline justify-between gap-3">
      <h3 id="recovery" className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Money still claimable</h3>
      <span className="font-mono text-xl font-semibold tabular-nums text-success">{money.format(audit.recoverable_inr)}</span>
    </div>
    <div aria-hidden="true" className="flex h-2 overflow-hidden rounded-full bg-muted">
      <span className="bg-foreground/70" style={{ width: paidShare + '%' }} />
      <span className="bg-success" style={{ width: backShare + '%' }} />
    </div>
    <p className="text-sm text-muted-foreground">
      Paid {money.format(audit.paid_inr)} of {money.format(audit.billed_inr)}. After review:{' '}
      <span className="font-medium text-foreground">{money.format(audit.after_review_inr)}</span>.
    </p>
    <ul className="flex flex-col divide-y text-sm">
      {rows.map(row => <li key={row.key} className="flex items-start gap-3 py-2">
        <span className={cn('mt-1.5 size-1.5 shrink-0 rounded-full', row.tone)} aria-hidden="true" />
        <span className="min-w-0 flex-1"><span className="block">{row.label}</span>
          <span className="text-xs text-muted-foreground">{row.tag}</span></span>
        <span className="font-mono tabular-nums">{money.format(row.amount)}</span>
      </li>)}
    </ul>
    <p className="text-xs text-muted-foreground">After co-pay. Extra bills by {shortDate.format(new Date(audit.file_extras_by))}.</p>
  </section>;
}

function Evidence({ items }) {
  if (!items?.length) return null;
  return <section aria-labelledby="evidence" className="flex flex-col gap-1">
    <h3 id="evidence" className="mb-2 text-xs font-medium uppercase tracking-wider text-muted-foreground">Facts used</h3>
    {items.map(({ kind, data }) => <div key={kind + data.id} className="border-t py-3 first-of-type:border-t-0 first-of-type:pt-0">
      {kind === 'customer' && <>
        <p className="flex items-center gap-2 text-sm font-medium"><UserRound className="size-4 text-muted-foreground" />{data.name}
          <span className="ml-auto font-mono text-xs font-normal text-muted-foreground">{data.id}</span></p>
        <dl className="mt-1.5"><Fact label="City">{data.city}</Fact><Fact label="Tier">{data.tier}</Fact></dl>
      </>}
      {kind === 'order' && data.claim && <ClaimFacts data={data} />}
      {kind === 'order' && !data.claim && <>
        <p className="flex items-center gap-2 text-sm font-medium"><Package className="size-4 text-muted-foreground" />{data.item}
          <span className="ml-auto font-mono text-xs font-normal text-muted-foreground">#{data.id}</span></p>
        <dl className="mt-1.5">
          <Fact label="Status">{data.status}</Fact>
          <Fact label="Total">{money.format(data.amount_inr)}</Fact>
          <Fact label="Updated">{clock.format(new Date(data.status_at))} IST</Fact>
        </dl>
      </>}
      {kind === 'policy' && <details className="group">
        <summary className="flex cursor-pointer list-none items-center gap-2 rounded-md text-sm font-medium outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 [&::-webkit-details-marker]:hidden">
          <FileText className="size-4 text-muted-foreground" />{data.title}
          <span className="ml-auto font-mono text-xs font-normal text-muted-foreground">{data.section}</span>
          <ChevronRight className="size-4 text-muted-foreground transition-transform group-open:rotate-90" />
        </summary>
        <p className="mt-2 pl-6 text-sm leading-relaxed text-muted-foreground">{data.body}</p>
      </details>}
    </div>)}
  </section>;
}

function Thinking() {
  return <div className="-mt-4 flex flex-col gap-3" aria-hidden="true">
    <Skeleton className="h-3 w-28" /><Skeleton className="h-5 w-full" /><Skeleton className="h-5 w-4/5" />
    <Skeleton className="mt-2 h-24 w-full rounded-xl" />
  </div>;
}

/** One check. When it flips to done during the call, the mark pops, the tick draws and the row glows once. */
function ChecklistItem({ item }) {
  const wasPassed = useRef(item.passed);
  const [justPassed, setJustPassed] = useState(false);
  useEffect(() => {
    if (item.passed && !wasPassed.current) setJustPassed(true);
    wasPassed.current = item.passed;
  }, [item.passed]);

  return <li className="relative flex items-center gap-2">
    {justPassed && <span aria-hidden="true" className="absolute -inset-x-1.5 -inset-y-0.5 rounded-md bg-success/12 animate-row-flash" />}
    {item.passed
      ? <CircleCheck className={cn('relative size-4 shrink-0 text-success', justPassed && 'check-draw animate-check-pop')} aria-label="Done" />
      : <Circle className="relative size-4 shrink-0 text-muted-foreground/60" aria-label="To do" />}
    <span className={cn('relative transition-colors duration-300', item.passed && 'text-muted-foreground')}>{item.label}</span>
  </li>;
}

/** Live call checklist: the same checks QA runs after the call, so the rep can close gaps now. */
function Checklist({ items }) {
  if (!items?.length) return null;
  const done = items.filter(item => item.passed).length;
  const next = items.find(item => !item.passed);
  return <section aria-labelledby="checklist-title" className="flex flex-col gap-3">
    <div className="flex items-baseline justify-between">
      <h3 id="checklist-title" className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Call checklist</h3>
      <span className="font-mono text-xs tabular-nums text-muted-foreground" aria-live="polite">
        {done}/{items.length}<span className="sr-only"> done</span>
      </span>
    </div>
    <ul className="grid grid-cols-1 gap-x-4 gap-y-2 text-sm sm:grid-cols-2">
      {items.map(item => <ChecklistItem key={item.key} item={item} />)}
    </ul>
    {next?.tip && <p className="text-sm text-muted-foreground"><span className="font-medium text-foreground">Next: </span>{next.tip}</p>}
  </section>;
}

const languageName = new Intl.DisplayNames(['en'], { type: 'language' });
const initials = name => name.split(/\s+/).filter(Boolean).slice(0, 2).map(word => word[0]).join('').toUpperCase();

/** Who is on the line, at a glance: name, ID, place, language and plan. */
function CustomerCard({ customer }) {
  if (!customer) return null;
  const language = customer.language && languageName.of(customer.language.split('-')[0]);
  return <section aria-label="Customer" className="flex items-start gap-3 rounded-xl border bg-background px-4 py-3.5 shadow-xs">
    <span aria-hidden="true" className="grid size-10 shrink-0 place-items-center rounded-full bg-primary/10 text-sm font-semibold text-primary">
      {initials(customer.name)}
    </span>
    <div className="flex min-w-0 flex-1 flex-col gap-1">
      <div className="flex min-w-0 items-baseline justify-between gap-3">
        <p className="truncate font-medium leading-tight">{customer.name}</p>
        <span className="shrink-0 font-mono text-xs text-muted-foreground">{customer.id}</span>
      </div>
      <p className="truncate text-sm text-muted-foreground">
        {[customer.city, language && `speaks ${language}`].filter(Boolean).join(' · ')}
      </p>
      {customer.tier && <span className="mt-1 w-fit rounded-full bg-muted px-2.5 py-0.5 text-xs font-medium">{customer.tier}</span>}
    </div>
  </section>;
}

/** The agent beside the call: its state, the next step, case actions and the facts behind them. */
export function AgentPanel({ call, mode, state, onCall, streams, onRecorded, className, enterprise }) {
  const lookup = state?.lookup;
  const labels = labelsOf(enterprise);
  const pending = state?.assist_pending;
  const orbState = agentState(lookup, pending, onCall);
  const note = STATUS_NOTES[lookup?.status];
  const ready = lookup?.status === 'ready' && lookup.suggestion;
  return <aside aria-label="Agent assist" className={cn('flex min-h-0 flex-col bg-surface', className)}>
    <AgentHeader state={orbState} mode={mode} streams={streams} />
    <div className="flex min-h-0 flex-1 flex-col gap-7 overflow-y-auto overscroll-contain p-5">
      <CustomerCard customer={call?.customer} />
      <AgentActivity working={orbState === 'thinking'} evidence={ready ? lookup.evidence : null} />
      {orbState === 'thinking' && !ready && <Thinking />}
      {note && <p className="text-sm text-muted-foreground">{note}</p>}
      {ready && <NextStep key={lookup.turn_id} lookup={lookup} state={orbState} stale={pending} />}
      {ready && <Recovery money={lookup.recovery} />}
      <CaseActions lookup={lookup} call={call} pending={pending} records={state?.case_actions} labels={labels} onRecorded={onRecorded} />
      <Checklist items={state?.checklist} />
      <Evidence items={lookup?.evidence} />
      {orbState === 'idle' && !lookup?.evidence?.length && <ol className="flex flex-col gap-3 text-sm text-muted-foreground">
        {[mode === 'cloud' ? 'Call the customer when they have joined.' : 'Wait for the customer to type.', `The agent listens and fetches their ${labels.record.toLowerCase()} and the matching policy.`, 'Follow the recommended action and record it here.'].map((step, index) =>
          <li key={step} className="flex gap-3"><span className="grid size-5 shrink-0 place-items-center rounded-full border font-mono text-[0.6875rem]">{index + 1}</span>{step}</li>)}
      </ol>}
    </div>
  </aside>;
}
