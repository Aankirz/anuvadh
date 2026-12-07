'use client';

import { useEffect, useState } from 'react';
import { Check, ClipboardCheck, Copy, Info, LoaderCircle, LogOut } from 'lucide-react';
import { AgentOrb } from '@/components/agent-orb';
import { AppHeader } from '@/components/app-header';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { request } from '@/lib/api';
import { DEFAULT_ENTERPRISE, findEnterprise, labelsOf, saveEnterprise, savedEnterprise } from '@/lib/enterprise';
import { cn } from '@/lib/utils';
import { useCallSession } from '@/hooks/use-call-session';
import { AgentPanel } from './agent-panel';
import { CallButtons, CallStatus, LanguageSelect, isOnCall } from './call-controls';
import { Composer, TranslationBar, Transcript } from './conversation';
import { LoadingScreen, ServerError } from './screen-states';
import { WrapUp } from './wrap-up';

function initials(name) {
  return name.split(' ').map(part => part[0]).slice(0, 2).join('');
}

function CustomerInitials({ name }) {
  return <span aria-hidden="true" className="grid size-7 shrink-0 place-items-center rounded-full bg-muted text-[0.6875rem] font-medium tracking-wide text-muted-foreground">
    {initials(name)}
  </span>;
}

/** Step one on the desk: which company's line this rep is answering. */
function EnterprisePicker({ enterprises, value, onChange, counts }) {
  return <fieldset className="flex flex-col gap-2">
    <legend className="mb-2 text-sm font-medium">Company</legend>
    <div role="radiogroup" aria-label="Company" className="grid gap-2">
      {enterprises.map(row => <button key={row.id} type="button" role="radio" aria-checked={value === row.id}
        onClick={() => onChange(row.id)}
        className={cn('group flex items-center gap-3 rounded-xl border p-3 text-left outline-none transition-[border-color,box-shadow,background-color]',
          'hover:bg-accent/60 focus-visible:ring-[3px] focus-visible:ring-ring/50',
          value === row.id ? 'border-foreground/70 bg-accent/40 shadow-sm' : 'border-border')}>
        <span aria-hidden="true" className="grid size-9 shrink-0 place-items-center rounded-lg text-base font-bold text-white"
          style={{ backgroundColor: row.accent }}>{row.name[0]}</span>
        <span className="flex min-w-0 flex-col leading-tight">
          <span className="truncate font-medium">{row.name}</span>
          <span className="truncate text-xs text-muted-foreground">
            {row.industry}{counts?.[row.id] != null && ` · ${counts[row.id]} customers`}
          </span>
        </span>
      </button>)}
    </div>
  </fieldset>;
}

function StartCall({ config, enterpriseId, onEnterprise, onEnter, ended, saved }) {
  const [selected, setSelected] = useState('');
  const [customers, setCustomers] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(ended);
  const companyOf = row => row.enterprise ?? DEFAULT_ENTERPRISE;
  const listed = customers?.filter(row => companyOf(row) === enterpriseId);
  const counts = customers && Object.fromEntries(config.enterprises.map(row =>
    [row.id, customers.filter(item => companyOf(item) === row.id).length]));
  const customer = listed?.some(row => row.id === selected) ? selected : listed?.[0]?.id || '';
  const current = listed?.find(row => row.id === customer);
  const records = labelsOf(findEnterprise(config.enterprises, enterpriseId)).records.toLowerCase();
  const details = row => [row.city, config.languages[row.language] ?? row.language, row.tier].join(' · ');

  useEffect(() => {
    request('/customers').then(setCustomers, problem => setError(problem.message));
  }, []);

  async function submit(event) {
    event.preventDefault();
    setError('');
    setBusy(true);
    try {
      onEnter(await request('/calls', { body: { customer_id: customer } }));
    } catch (problem) {
      setError(problem.message);
      setBusy(false);
    }
  }

  return <main className="mx-auto grid w-full max-w-5xl flex-1 content-start items-start gap-10 px-4 py-8 sm:px-6 md:content-center md:items-center md:gap-12 md:py-12 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
    <form onSubmit={submit} className="flex max-w-sm flex-col gap-6">
      <div className="flex flex-col gap-2">
        <h1 className="text-3xl font-semibold tracking-tight">Start a support call</h1>
        <p className="text-muted-foreground text-pretty">Pick the company and the customer. The agent loads their {records} and the company&apos;s policies as you talk.</p>
      </div>
      <>
          <EnterprisePicker enterprises={config.enterprises} value={enterpriseId} onChange={onEnterprise} counts={counts} />
          <div className="flex flex-col gap-2">
            <Label htmlFor="customer">Customer</Label>
            <Select value={customer} onValueChange={setSelected}>
              {/* Closed: one calm row. The value is rendered by hand because the trigger clamps to one line. */}
              <SelectTrigger id="customer" className="h-12 w-full gap-3 pl-2.5">
                <SelectValue placeholder="No customers found" className="min-w-0 flex-1">
                  {current && <span className="flex min-w-0 flex-1 items-center gap-3">
                    <CustomerInitials name={current.name} />
                    <span className="truncate font-medium text-foreground">{current.name}</span>
                    <span className="truncate text-xs text-muted-foreground">{details(current)}</span>
                  </span>}
                </SelectValue>
              </SelectTrigger>
              <SelectContent position="popper" sideOffset={6}>
                {(listed ?? []).map(row => <SelectItem key={row.id} value={row.id} className="py-2 pl-2">
                  <span className="flex items-center gap-3">
                    <CustomerInitials name={row.name} />
                    <span className="flex flex-col gap-0.5 leading-tight">
                      <span className="font-medium">{row.name}</span>
                      <span className="text-xs text-muted-foreground">{details(row)}</span>
                    </span>
                  </span>
                </SelectItem>)}
              </SelectContent>
            </Select>
          </div>
        </>
      <Button size="lg" disabled={busy || !customer}>{busy && <LoaderCircle className="animate-spin" />}Open call</Button>
      {error && <p className="text-sm text-destructive" role="alert">{error}</p>}
      {saved && !error && <p className="flex items-center gap-2 text-sm text-success" role="status">
        <ClipboardCheck className="size-4" />Call saved{saved.ticket ? ` · ticket ${saved.ticket.id} sent to ${saved.ticket.team}` : ''}.
      </p>}
    </form>
    <div className="flex w-full max-w-sm flex-col gap-8 justify-self-center">
      <div className="relative hidden aspect-square w-56 self-center md:block" aria-hidden="true">
        <AgentOrb state="idle" className="size-full" />
      </div>
      <TryItSteps />
    </div>
  </main>;
}

/** Hackathon demo guide: judges play both sides, so the start screen says how. */
function TryItSteps() {
  const steps = [
    'Pick any company.',
    'Pick any customer. Each one speaks a different language.',
    'Open the call, then share the call code with the customer: open the join link on your phone or in another browser.',
    'Press Call and speak in your language. The customer hears it in theirs.',
  ];
  return <section aria-labelledby="try-it" className="flex flex-col gap-4">
    <h2 id="try-it" className="text-sm font-medium">How to try it</h2>
    <ol className="flex flex-col gap-3">
      {steps.map((step, index) => <li key={index} className="flex gap-3 text-sm text-muted-foreground">
        <span className="grid size-6 shrink-0 place-items-center rounded-full border font-mono text-xs text-foreground">{index + 1}</span>
        <span className="pt-0.5 text-pretty">{step}</span>
      </li>)}
    </ol>
    <p className="flex gap-2 text-xs text-muted-foreground text-pretty"><Info className="mt-px size-3.5 shrink-0" />
      This is a hackathon prototype, so you play both the support executive and the customer. In a real rollout the customer is simply on the phone line.</p>
  </section>;
}

/** The next thing to do on the call, shown until the conversation starts. */
function NextStep({ joined, onCall, hasTurns }) {
  if (hasTurns && !onCall) return null;
  const text = !joined
    ? 'Next: copy the call code above (it copies the join link) and open it on your phone or in another browser. That screen is the customer.'
    : !onCall
      ? 'Customer joined. Press Call and speak in your language; they hear you in theirs.'
      : hasTurns
        ? null
        : 'Talk as the customer on the other device. Agent assist on the right finds their details and suggests the next step. End the call to see the wrap-up.';
  if (!text) return null;
  return <p role="status" className="basis-full flex items-start gap-2 rounded-md bg-muted/60 px-3 py-2 text-sm text-muted-foreground">
    <Info className="mt-0.5 size-4 shrink-0" />{text}
  </p>;
}

function CopyLink({ code }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    const url = new URL('/customer/', location.href);
    url.searchParams.set('code', code);
    try {
      await navigator.clipboard.writeText(url.href);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  }
  return <Tooltip>
    <TooltipTrigger asChild>
      <button type="button" onClick={copy}
        className="group flex items-center gap-2 rounded-lg border px-2.5 py-1 text-left outline-none transition-colors hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50">
        <span className="flex flex-col leading-tight">
          <span className="text-[0.6875rem] text-muted-foreground">Call code</span>
          <span className="font-mono text-sm font-medium tracking-[0.14em]">{code}</span>
        </span>
        {copied ? <Check className="size-4 text-success" /> : <Copy className="size-4 text-muted-foreground group-hover:text-foreground" />}
      </button>
    </TooltipTrigger>
    <TooltipContent>{copied ? 'Join link copied' : 'Copy the customer join link'}</TooltipContent>
  </Tooltip>;
}

/** Leaving drops the rep's access to the call, so an unsaved conversation asks once before it is lost. */
function LeaveButton({ unsaved, onLeave }) {
  const [confirming, setConfirming] = useState(false);
  if (confirming) return <span role="group" aria-label="Leave without saving?" className="flex items-center gap-1 text-sm">
    <span className="px-1 text-muted-foreground">Leave without saving?</span>
    <Button size="sm" variant="destructive" onClick={onLeave}>Leave</Button>
    <Button size="sm" variant="ghost" autoFocus onClick={() => setConfirming(false)}>Stay</Button>
  </span>;
  return <Tooltip>
    <TooltipTrigger asChild>
      <Button variant="ghost" size="icon-sm" aria-label="Leave call" onClick={() => unsaved ? setConfirming(true) : onLeave()}><LogOut /></Button>
    </TooltipTrigger>
    <TooltipContent>Leave call</TooltipContent>
  </Tooltip>;
}

/** The customer closed their tab or switched phones: free their place so the same code works again. */
function LetCustomerRejoin({ call, onDone }) {
  const [busy, setBusy] = useState(false);
  async function release() {
    setBusy(true);
    try {
      await request(`/calls/${call.code}/leave`, { token: call.token, body: {} });
      await onDone();
    } catch {
      // ponytail: no inline error; the status line shows the real state on the next poll (every few seconds).
    } finally {
      setBusy(false);
    }
  }
  return <Tooltip>
    <TooltipTrigger asChild>
      <Button size="sm" variant="ghost" disabled={busy} onClick={release}>Let customer rejoin</Button>
    </TooltipTrigger>
    <TooltipContent>Frees the code so the customer can join again from another tab or phone.</TooltipContent>
  </Tooltip>;
}

function CallBar({ session, wrapping, onWrapUp }) {
  const { config, desk, voice, captions, language, setLanguage, leave } = session;
  const { call, state } = desk;
  const afterCall = voice.stage === 'ended' && state?.turns.length > 0;
  return <div className="flex flex-wrap items-center gap-x-6 gap-y-3 border-b px-4 py-3 sm:px-6">
    <div className="flex min-w-0 items-center gap-3">
      <span className="grid size-10 shrink-0 place-items-center rounded-full bg-muted text-sm font-medium">{initials(call.customer.name)}</span>
      <div className="min-w-0">
        <p className="truncate font-medium leading-tight">{call.customer.name}</p>
        <CallStatus voice={voice} role="rep" customerJoined={state?.customer_joined} className="text-muted-foreground" />
      </div>
    </div>
    <div className="ml-auto flex flex-wrap items-center gap-2">
      <CopyLink code={call.code} />
      <label className="sr-only" htmlFor="rep-language">You speak</label>
      <LanguageSelect id="rep-language" value={language} onChange={setLanguage} languages={config.languages} />
      {/* After a call ends, wrapping up is the next job, so it takes the primary button. */}
      <CallButtons voice={voice} role="rep" canCall={state?.customer_joined} quiet={afterCall} />
      {!isOnCall(voice) && !wrapping && state?.turns.length > 0 &&
        <Button size="sm" variant={afterCall ? 'default' : 'outline'} onClick={onWrapUp}><ClipboardCheck />Wrap up</Button>}
      {state?.customer_joined && !isOnCall(voice) && !state?.closed && <LetCustomerRejoin call={call} onDone={desk.refresh} />}
      <LeaveButton unsaved={state?.turns.length > 0} onLeave={() => leave()} />
    </div>
    <NextStep joined={state?.customer_joined} onCall={isOnCall(voice)} hasTurns={state?.turns.length > 0} />
    <TranslationBar session={session} className="basis-full" />
    {(voice.error || captions.error || desk.connection) && <p role="alert" className="basis-full text-sm text-warning">
      {voice.error || captions.error || desk.connection}
    </p>}
  </div>;
}

function Desk({ session, enterprise, onSaved }) {
  const { config, desk, voice, captions, language } = session;
  const onCall = isOnCall(voice);
  const [wrapping, setWrapping] = useState(false);
  // After-call work starts as soon as a call with a conversation ends.
  useEffect(() => {
    if (voice.stage === 'ended' && desk.state?.turns.length) setWrapping(true);
  }, [voice.stage, desk.state?.turns.length]);
  const emptyText = config.mode === 'cloud'
    ? 'Call the customer. Their words appear here as live captions.'
    : 'Local demo: captions need Google Cloud. The customer can type from their screen.';
  return <div className="flex min-h-0 w-full flex-1 flex-col">
    <CallBar session={session} wrapping={wrapping} onWrapUp={() => setWrapping(true)} />
    <div className="grid min-h-0 flex-1 lg:grid-cols-[minmax(0,1fr)_minmax(360px,0.9fr)]">
      <section aria-label="Conversation" className="flex min-h-[280px] flex-col sm:min-h-[420px] lg:min-h-0 lg:border-r">
        <Transcript className="flex-1" turns={desk.state?.turns} viewer="rep" languages={config.languages} brand={enterprise?.name}
          preview={captions.preview} previewLanguage={language} emptyText={emptyText} />
        <div className="border-t p-4 sm:px-6">
          <Composer call={desk.call} language={language} maxChars={config.max_turn_chars}
            placeholder="Type a reply to the customer" onSent={desk.refresh} />
        </div>
      </section>
      {wrapping
        ? <WrapUp className="border-t bg-surface lg:border-t-0" call={desk.call} onBack={() => setWrapping(false)} onSaved={onSaved} />
        : <AgentPanel className="border-t lg:border-t-0" call={desk.call} mode={config.mode} state={desk.state} onCall={onCall} enterprise={enterprise}
          streams={[voice.stream, voice.remoteStream]} onRecorded={desk.refresh} />}
    </div>
  </div>;
}

export default function RepDesk() {
  const session = useCallSession('rep');
  const { config, configError, retryConfig, desk, voice } = session;
  const [saved, setSaved] = useState(null);
  const [picked, setPicked] = useState(null);
  useEffect(() => setPicked(savedEnterprise()), []);
  // On a call the company is the customer's; before one, the company the rep picked.
  const enterpriseId = desk.call?.customer?.enterprise ?? picked;
  const enterprise = config && enterpriseId ? findEnterprise(config.enterprises, enterpriseId) : null;
  function pick(id) {
    saveEnterprise(id);
    setPicked(id);
  }
  return <div className="flex h-dvh flex-col">
    <audio ref={voice.audio} autoPlay />
    <AppHeader section="Support desk" mode={config?.mode} enterprise={enterprise} />
    {configError ? <ServerError message={configError} onRetry={retryConfig} />
      : !config || !enterprise ? <LoadingScreen />
        : !desk.call ? <StartCall config={config} enterpriseId={enterprise.id} onEnterprise={pick}
          onEnter={data => { setSaved(null); desk.enter(data); }} ended={desk.ended} saved={saved} />
          : <Desk session={session} enterprise={enterprise} onSaved={record => { setSaved(record); session.leave(); }} />}
  </div>;
}
