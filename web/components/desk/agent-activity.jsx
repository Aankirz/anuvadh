'use client';

import { useEffect, useRef, useState } from 'react';
import { Check, FileText, Package, UserRound } from 'lucide-react';

const TICK_MS = 100;
const WORKING_LABEL = 'Checking the customer, their records and policies';
const SOURCE_ICONS = { customer: UserRound, order: Package, policy: FileText };

/** What the agent looked at, in plain words: "Asha Rao", "Order #O-1", "Refunds §2". */
function sourceLabel({ kind, data }) {
  if (kind === 'customer') return data.name;
  if (kind === 'order') return (data.claim ? 'Claim #' : 'Order #') + data.id;
  return data.title;
}

/** Seconds the rep has been waiting on this lookup; the last run's total once it finishes. */
function useLookupTimer(working) {
  const startedAt = useRef(null);
  const [elapsed, setElapsed] = useState(null);

  useEffect(() => {
    if (!working) {
      startedAt.current = null;
      return undefined;
    }
    startedAt.current = performance.now();
    setElapsed(0);
    const timer = setInterval(() => setElapsed((performance.now() - startedAt.current) / 1000), TICK_MS);
    return () => clearInterval(timer);
  }, [working]);

  return elapsed;
}

function WorkingDots() {
  return <span aria-hidden="true" className="flex size-4 shrink-0 items-center justify-center gap-0.5 text-info">
    {[0, 150, 300].map(delay =>
      <span key={delay} className="activity-dot size-1 rounded-full bg-current" style={{ animationDelay: delay + 'ms' }} />)}
  </span>;
}

function Working({ elapsed }) {
  return <p className="flex h-7 items-center gap-2.5 text-sm" role="status">
    <WorkingDots />
    <span className="activity-sweep font-medium">{WORKING_LABEL}</span>
    <span aria-hidden="true" className="ml-auto font-mono text-xs tabular-nums text-muted-foreground">
      {(elapsed ?? 0).toFixed(1)}s
    </span>
  </p>;
}

function Done({ evidence, elapsed }) {
  return <div className="flex min-h-7 items-center gap-2.5 text-sm animate-caption-in">
    <Check aria-hidden="true" className="size-4 shrink-0 text-success" />
    <span className="sr-only">Checked</span>
    <ul className="flex min-w-0 flex-wrap items-center gap-1.5" aria-label="Sources checked">
      {evidence.map(item => {
        const Icon = SOURCE_ICONS[item.kind];
        return <li key={item.kind + item.data.id}
          className="flex max-w-48 items-center gap-1 rounded-md bg-muted px-1.5 py-0.5 text-xs text-muted-foreground">
          <Icon aria-hidden="true" className="size-3 shrink-0" />
          <span className="truncate">{sourceLabel(item)}</span>
        </li>;
      })}
    </ul>
    {elapsed > 0 && <span className="ml-auto shrink-0 font-mono text-xs tabular-nums text-muted-foreground">
      {elapsed.toFixed(1)}s
    </span>}
  </div>;
}

/**
 * The agent's activity line, after beui's Agent Activity pattern: while a lookup runs it says what it is
 * checking and for how long; when advice lands it collapses to the sources it actually used.
 */
export function AgentActivity({ working, evidence }) {
  const elapsed = useLookupTimer(working);
  if (working) return <Working elapsed={elapsed} />;
  if (!evidence?.length) return null;
  return <Done evidence={evidence} elapsed={elapsed} />;
}
