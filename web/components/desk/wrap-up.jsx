'use client';

import { useEffect, useState } from 'react';
import { Check, Clock, LoaderCircle, Ticket, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import { request } from '@/lib/api';
import { cn } from '@/lib/utils';

const PRIORITY_TONE = { urgent: 'text-destructive', high: 'text-warning', normal: 'text-muted-foreground' };

export function formatDuration(seconds) {
  if (!seconds) return '0:00';
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

function scoreTone(score) {
  if (score >= 85) return 'text-success';
  return score >= 60 ? 'text-warning' : 'text-destructive';
}

/** A ring that fills to the QA score. */
export function ScoreRing({ score, size = 64 }) {
  const radius = size / 2 - 4;
  const length = 2 * Math.PI * radius;
  return <div className="relative grid shrink-0 place-items-center" style={{ width: size, height: size }}>
    <svg width={size} height={size} className="-rotate-90" aria-hidden="true">
      <circle cx={size / 2} cy={size / 2} r={radius} fill="none" strokeWidth="4" className="stroke-muted" />
      <circle cx={size / 2} cy={size / 2} r={radius} fill="none" strokeWidth="4" strokeLinecap="round"
        className={cn('stroke-current transition-[stroke-dashoffset] duration-700 ease-out', scoreTone(score))}
        strokeDasharray={length} strokeDashoffset={length * (1 - score / 100)} />
    </svg>
    <span className="absolute font-mono text-sm font-semibold tabular-nums">{score}</span>
  </div>;
}

export function QaChecks({ qa }) {
  return <ul className="flex flex-col gap-2.5">
    {qa.checks.map(item => <li key={item.key} className="flex gap-2.5 text-sm">
      {item.passed
        ? <Check className="mt-0.5 size-4 shrink-0 text-success" aria-label="Passed" />
        : <X className="mt-0.5 size-4 shrink-0 text-destructive" aria-label="Missed" />}
      <span>
        <span className={item.passed ? 'text-muted-foreground' : 'font-medium'}>{item.label}</span>
        {item.tip && <span className="block text-muted-foreground">{item.tip}</span>}
      </span>
    </li>)}
  </ul>;
}

/** Where the record stands in the QuickBite CRM, when the desk is connected to one. */
export function CrmReference({ record }) {
  if (record?.crm_id) return <span>CRM {record.crm_id}</span>;
  if (record?.crm_status === 'failed') return <span className="text-warning">Not sent to CRM</span>;
  return null;
}

export function TicketCard({ ticket }) {
  return <div className="rounded-xl border p-4">
    <div className="flex items-center gap-2 text-sm font-medium">
      <Ticket className="size-4 text-muted-foreground" />{ticket.title}
      <span className="ml-auto flex flex-col items-end font-mono text-xs text-muted-foreground">
        {ticket.id}<CrmReference record={ticket} />
      </span>
    </div>
    <dl className="mt-3 grid grid-cols-3 gap-3 text-sm">
      <div><dt className="text-xs text-muted-foreground">Team</dt><dd className="font-medium">{ticket.team}</dd></div>
      <div><dt className="text-xs text-muted-foreground">Priority</dt><dd className={cn('font-medium capitalize', PRIORITY_TONE[ticket.priority])}>{ticket.priority}</dd></div>
      <div><dt className="text-xs text-muted-foreground">Reply within</dt><dd className="font-medium">{ticket.sla_hours} h</dd></div>
    </dl>
  </div>;
}

function OutcomePicker({ outcomes, value, suggested, onChange }) {
  return <div role="radiogroup" aria-labelledby="outcome-label" className="flex flex-col gap-1.5">
    {Object.entries(outcomes).filter(([key]) => key !== 'no_conversation' || suggested === 'no_conversation').map(([key, label]) =>
      <button key={key} type="button" role="radio" aria-checked={value === key} onClick={() => onChange(key)}
        className={cn('flex items-center gap-3 rounded-lg border px-3 py-2.5 text-left text-sm outline-none transition-colors focus-visible:ring-[3px] focus-visible:ring-ring/50',
          value === key ? 'border-foreground/60 bg-accent' : 'hover:bg-accent/60')}>
        <span className={cn('grid size-4 shrink-0 place-items-center rounded-full border', value === key && 'border-foreground')}>
          {value === key && <span className="size-2 rounded-full bg-foreground" />}
        </span>
        {label}
        {key === suggested && <span className="ml-auto text-xs text-muted-foreground">Suggested</span>}
      </button>)}
  </div>;
}

function useDraft(call, outcome) {
  const [draft, setDraft] = useState(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let current = true;
    const query = outcome ? '?outcome=' + encodeURIComponent(outcome) : '';
    request('/calls/' + call.code + '/wrapup' + query, { token: call.token })
      .then(data => current && setDraft(data))
      .catch(problem => current && setError(problem.message));
    return () => { current = false; };
  }, [call, outcome]);
  return { draft, error };
}

/** After the call: confirm the outcome, check the ticket and QA, add notes, save. */
export function WrapUp({ call, onSaved, onBack, className }) {
  const [outcome, setOutcome] = useState(null);
  const [notes, setNotes] = useState('');
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState('');
  const { draft, error } = useDraft(call, outcome);
  // The draft for a newly picked outcome is still loading: saving now would record the old one.
  const stale = Boolean(outcome && draft && draft.outcome !== outcome);

  async function save(event) {
    event.preventDefault();
    setSaving(true);
    setSaveError('');
    try {
      onSaved(await request('/calls/' + call.code + '/wrapup', { token: call.token, body: { outcome: draft.outcome, notes } }));
    } catch (problem) {
      setSaveError(problem.message);
      setSaving(false);
    }
  }

  if (error) return <div className={cn('p-6 text-sm text-destructive', className)} role="alert">{error}</div>;
  if (!draft) return <div className={cn('flex flex-col gap-4 p-6', className)} aria-busy="true">
    <Skeleton className="h-6 w-40" /><Skeleton className="h-16 w-full" /><Skeleton className="h-40 w-full" />
  </div>;

  return <form onSubmit={save} aria-label="Wrap up the call" className={cn('flex min-h-0 flex-col', className)}>
    <div className="flex items-center gap-3 border-b px-5 py-4">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Wrap up</h2>
        <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <Clock className="size-3.5" />{formatDuration(draft.duration_seconds)} · {draft.turn_count} turns · {draft.intent_label}
        </p>
      </div>
      <Button type="button" variant="ghost" size="sm" className="ml-auto" onClick={onBack}>Back to assist</Button>
    </div>
    <div className="flex min-h-0 flex-1 flex-col gap-7 overflow-y-auto overscroll-contain p-5">
      <section className="flex flex-col gap-2">
        <h3 className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Summary</h3>
        <p className="text-[0.9375rem] leading-relaxed">{draft.summary}</p>
      </section>
      <section className="flex flex-col gap-2">
        <h3 id="outcome-label" className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Outcome</h3>
        <OutcomePicker outcomes={draft.outcomes} value={outcome ?? draft.outcome} suggested={draft.suggested_outcome} onChange={setOutcome} />
        {draft.reason && <p className="text-sm text-muted-foreground">Open because: {draft.reason.toLowerCase()}.</p>}
      </section>
      {draft.ticket && <section className="flex flex-col gap-2">
        <h3 className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Ticket to raise</h3>
        <TicketCard ticket={draft.ticket} />
      </section>}
      <section className="flex flex-col gap-3">
        <h3 className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Call quality</h3>
        <div className="flex items-center gap-4">
          <ScoreRing score={draft.qa.score} />
          <p className="text-sm text-muted-foreground">Checked on every call against the QuickBite handling guide.
            {draft.qa.avg_reply_seconds != null && ` Average reply time ${draft.qa.avg_reply_seconds}s.`}</p>
        </div>
        <QaChecks qa={draft.qa} />
      </section>
      <section className="flex flex-col gap-2">
        <Label htmlFor="wrap-notes">Notes for the {draft.ticket ? 'ticket' : 'record'}</Label>
        <textarea id="wrap-notes" rows={3} maxLength={1000} value={notes} onChange={event => setNotes(event.target.value)}
          placeholder="Anything the next person should know"
          className="min-h-20 rounded-lg border bg-transparent px-3 py-2 text-sm shadow-xs outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/30" />
      </section>
    </div>
    <div className="flex items-center gap-3 border-t px-5 py-4">
      {saveError && <p className="text-sm text-destructive" role="alert">{saveError}</p>}
      <Button className="ml-auto" disabled={saving || stale}>{saving && <LoaderCircle className="animate-spin" />}
        {draft.ticket ? 'Save and raise ticket' : 'Save call'}</Button>
    </div>
  </form>;
}
