'use client';

import { useEffect, useState } from 'react';
import { Mic, MicOff, Phone, PhoneOff } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { cn } from '@/lib/utils';

const ON_CALL = new Set(['calling', 'connecting', 'active']);

export function isOnCall(voice) {
  return ON_CALL.has(voice.stage);
}

/** Seconds since the call connected, as m:ss. */
function useCallTimer(active) {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    if (!active) return setSeconds(0);
    const started = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [active]);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

export function callStatus(voice, role, customerJoined, brand = '') {
  const support = `${brand} Support`.trim();
  if (voice.incoming) return { text: `${support} is calling`, tone: 'ringing' };
  if (voice.stage === 'calling') return { text: role === 'rep' ? 'Ringing the customer' : 'Calling', tone: 'ringing' };
  if (voice.stage === 'connecting') return { text: 'Connecting', tone: 'ringing' };
  if (voice.stage === 'active') return { text: 'On call', tone: 'live' };
  if (voice.stage === 'ended') return { text: 'Call ended', tone: 'idle' };
  if (role === 'rep') return customerJoined
    ? { text: 'Customer is ready', tone: 'ready' }
    : { text: 'Waiting for the customer to join', tone: 'idle' };
  return { text: `Waiting for ${support} to call`, tone: 'idle' };
}

const DOT = { live: 'bg-success', ringing: 'bg-info animate-pulse', ready: 'bg-info', idle: 'bg-muted-foreground/40' };

export function CallStatus({ voice, role, customerJoined, className, brand }) {
  const status = callStatus(voice, role, customerJoined, brand);
  const timer = useCallTimer(voice.stage === 'active');
  return <p role="status" className={cn('flex items-center gap-2 text-sm', className)}>
    <span className={cn('size-2 shrink-0 rounded-full', DOT[status.tone])} aria-hidden="true" />
    <span>{status.text}</span>
    {voice.stage === 'active' && <span className="font-mono text-xs tabular-nums text-muted-foreground">{timer}</span>}
  </p>;
}

export function LanguageSelect({ id, value, onChange, languages, disabled, className }) {
  return <Select value={value} onValueChange={onChange} disabled={disabled}>
    <SelectTrigger id={id} size="sm" className={cn('w-[8.5rem]', className)}><SelectValue /></SelectTrigger>
    <SelectContent>
      {Object.entries(languages).map(([tag, name]) => <SelectItem key={tag} value={tag}>{name}</SelectItem>)}
    </SelectContent>
  </Select>;
}

/** Mute + hang up while on a call; the rep also gets "Call customer" when idle. */
export function CallButtons({ voice, role, canCall, size = 'sm', quiet = false }) {
  if (voice.incoming) return <div className="flex gap-2">
    <Button size={size} className="bg-success text-white hover:bg-success/90" onClick={voice.answer}><Phone />Answer</Button>
    <Button size={size} variant="destructive" onClick={voice.hangUp}><PhoneOff />Decline</Button>
  </div>;
  if (isOnCall(voice)) return <div className="flex gap-2">
    <Button size={size} variant="outline" aria-pressed={voice.muted} onClick={voice.toggleMute}>
      {voice.muted ? <MicOff /> : <Mic />}{voice.muted ? 'Unmute' : 'Mute'}
    </Button>
    <Button size={size} variant="destructive" onClick={voice.hangUp}><PhoneOff />Hang up</Button>
  </div>;
  if (role !== 'rep') return null;
  return <Button size={size} variant={quiet ? 'outline' : 'default'} disabled={!canCall} onClick={voice.start}>
    <Phone />{voice.stage === 'ended' ? 'Call again' : 'Call customer'}
  </Button>;
}
