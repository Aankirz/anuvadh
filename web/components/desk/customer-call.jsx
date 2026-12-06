'use client';

import { useEffect, useState } from 'react';
import { LoaderCircle, Mic, MicOff, Phone, PhoneOff } from 'lucide-react';
import { AppHeader, Mark } from '@/components/app-header';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { cn } from '@/lib/utils';
import { request } from '@/lib/api';
import { findEnterprise } from '@/lib/enterprise';
import { useCallSession } from '@/hooks/use-call-session';
import { CallStatus, LanguageSelect, isOnCall } from './call-controls';
import { Composer, TranslationBar, Transcript } from './conversation';
import { LoadingScreen, ServerError } from './screen-states';

const RECENT_TURNS = 6;

function JoinCall({ config, onEnter, ended }) {
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(ended);
  useEffect(() => setCode(new URLSearchParams(location.search).get('code')?.toUpperCase() ?? ''), []);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      onEnter(await request('/join', { body: { code } }));
    } catch (problem) {
      setError(problem.message);
      setBusy(false);
    }
  }

  return <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center px-4 py-12">
    <form onSubmit={submit} className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <h1 className="text-3xl font-semibold tracking-tight">Join your support call</h1>
        <p className="text-muted-foreground">Enter the code our support team gave you.</p>
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor="code">Call code</Label>
        <Input id="code" required autoComplete="off" autoCapitalize="characters" spellCheck={false}
          maxLength={config.code_length} placeholder={'•'.repeat(config.code_length)} value={code}
          className="h-12 text-center font-mono text-lg tracking-[0.3em]"
          onChange={event => setCode(event.target.value.toUpperCase().replace(/\s/g, ''))} />
      </div>
      <Button size="lg" disabled={busy || code.length !== config.code_length}>{busy && <LoaderCircle className="animate-spin" />}Join call</Button>
      {error && <p className="text-sm text-destructive" role="alert">{error}</p>}
    </form>
  </main>;
}

function RoundButton({ label, tone = 'neutral', pressed, onClick, children }) {
  return <div className="flex flex-col items-center gap-2">
    <button type="button" onClick={onClick} aria-label={label} aria-pressed={pressed}
      className={cn('grid size-16 place-items-center rounded-full outline-none transition-[background-color,transform] duration-150 active:scale-95 focus-visible:ring-[3px] focus-visible:ring-ring/50 [&_svg]:size-6',
        tone === 'answer' && 'bg-success text-white hover:bg-success/90',
        tone === 'end' && 'bg-destructive text-white hover:bg-destructive/90',
        tone === 'neutral' && (pressed ? 'bg-foreground text-background' : 'bg-muted hover:bg-accent'))}>
      {children}
    </button>
    <span className="text-xs text-muted-foreground">{label}</span>
  </div>;
}

function Controls({ voice }) {
  if (voice.incoming) return <div className="flex justify-center gap-14">
    <RoundButton label="Decline" tone="end" onClick={voice.hangUp}><PhoneOff /></RoundButton>
    <RoundButton label="Answer" tone="answer" onClick={voice.answer}><Phone /></RoundButton>
  </div>;
  if (!isOnCall(voice)) return null;
  return <div className="flex justify-center gap-14">
    <RoundButton label={voice.muted ? 'Unmute' : 'Mute'} pressed={voice.muted} onClick={voice.toggleMute}>
      {voice.muted ? <MicOff /> : <Mic />}
    </RoundButton>
    <RoundButton label="Hang up" tone="end" onClick={voice.hangUp}><PhoneOff /></RoundButton>
  </div>;
}

function Avatar({ voice }) {
  const ringing = voice.incoming || voice.stage === 'calling' || voice.stage === 'connecting';
  return <div className="relative grid size-24 place-items-center">
    {ringing && <>
      <span className="absolute inset-0 rounded-full bg-info/40 animate-ring" aria-hidden="true" />
      <span className="absolute inset-0 rounded-full bg-info/30 animate-ring [animation-delay:0.5s]" aria-hidden="true" />
    </>}
    <span className={cn('relative grid size-24 place-items-center rounded-full bg-foreground text-background transition-[box-shadow]',
      voice.stage === 'active' && 'ring-[6px] ring-success/25')}>
      <Mark className="h-9" />
    </span>
  </div>;
}

function CallEnded({ closed, brand, onDone }) {
  const ticket = closed.ticket;
  return <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-6 px-4 py-12" role="status">
    <div className="flex flex-col gap-2">
      <h1 className="text-3xl font-semibold tracking-tight">Your call has ended</h1>
      <p className="text-pretty text-muted-foreground">{ticket
        ? <>The {ticket.team} team will reply within {ticket.sla_hours} hours. Your reference is <span className="font-mono text-foreground">{ticket.id}</span>.</>
        : `Thanks for calling ${`${brand} Support`.trim()}.`}</p>
    </div>
    <Button size="lg" variant="outline" onClick={onDone}>Done</Button>
  </main>;
}

function OnCall({ session, brand }) {
  const { config, desk, voice, captions, language, setLanguage, leave } = session;
  if (desk.state?.closed) return <CallEnded closed={desk.state.closed} brand={brand} onDone={() => leave()} />;
  const turns = desk.state?.turns.slice(-RECENT_TURNS);
  return <main className="mx-auto flex w-full max-w-md min-h-0 flex-1 flex-col px-4 pb-6 pt-10">
    <div className="flex flex-col items-center gap-4 text-center">
      <Avatar voice={voice} />
      <div className="flex flex-col items-center gap-1">
        <h1 className="text-xl font-semibold tracking-tight">{brand} Support</h1>
        <CallStatus voice={voice} role="customer" brand={brand} className="text-muted-foreground" />
      </div>
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <label htmlFor="customer-language">I speak</label>
        <LanguageSelect id="customer-language" value={language} onChange={setLanguage} languages={config.languages}
          disabled={voice.stage === 'active'} />
      </div>
      <TranslationBar session={session} className="justify-center" />
    </div>
    {(voice.error || captions.error || desk.connection) && <p role="alert" className="mt-4 text-center text-sm text-warning">
      {voice.error || captions.error || desk.connection}
    </p>}
    <section aria-label="Live captions" className="mt-8 flex min-h-[180px] flex-1 flex-col overflow-hidden rounded-2xl border bg-surface">
      <Transcript className="flex-1" turns={turns} viewer="customer" languages={config.languages} brand={brand}
        preview={captions.preview} previewLanguage={language}
        emptyText={config.mode === 'cloud' ? 'What you both say appears here as captions.' : 'Type what you would say below.'} />
      {config.mode === 'local' && <div className="border-t p-3">
        <Composer call={desk.call} language={language} maxChars={config.max_turn_chars} placeholder="Type what you would say" onSent={desk.refresh} />
      </div>}
    </section>
    <div className="mt-8 flex flex-col items-center gap-6">
      <Controls voice={voice} />
      <Button variant="link" size="sm" className="text-muted-foreground" onClick={() => leave()}>Leave call</Button>
    </div>
  </main>;
}

export default function CustomerCall() {
  const session = useCallSession('customer');
  const { config, configError, retryConfig, desk, voice } = session;
  // The company is known once the call's first snapshot arrives; until then the screen just says Support.
  const enterprise = config && desk.state?.enterprise ? findEnterprise(config.enterprises, desk.state.enterprise) : null;
  return <div className="flex h-dvh flex-col">
    <audio ref={voice.audio} autoPlay />
    <AppHeader section="Support" nav={false} enterprise={enterprise} />
    {configError ? <ServerError message={configError} onRetry={retryConfig} />
      : !config ? <LoadingScreen />
        : !desk.call ? <JoinCall config={config} onEnter={desk.enter} ended={desk.ended} />
          : <OnCall session={session} brand={enterprise?.name ?? ''} />}
  </div>;
}
