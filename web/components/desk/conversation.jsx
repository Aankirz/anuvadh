'use client';

import { useEffect, useRef, useState } from 'react';
import { ArrowUp, LoaderCircle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { cn } from '@/lib/utils';
import { sendTurn } from '@/hooks/use-call-session';

const time = new Intl.DateTimeFormat('en-IN', { hour: 'numeric', minute: '2-digit' });
export const USE_REPLY_EVENT = 'anuvadh:use-reply';

function speakerName(speaker, viewer, brand) {
  if (speaker === viewer) return 'You';
  return speaker === 'rep' ? `${brand ?? ''} Support`.trim() : 'Customer';
}

function Turn({ turn, viewer, languages, brand }) {
  const mine = turn.speaker === viewer;
  // The other person's words in the viewer's language, with what they actually said underneath.
  const translated = !mine && turn.translation?.text;
  const language = languages[turn.language] ?? turn.language;
  return <li className={cn('flex max-w-[85%] flex-col gap-1 animate-caption-in', mine ? 'ml-auto items-end' : 'items-start')}>
    <div className="flex items-baseline gap-2 px-1 text-xs text-muted-foreground">
      <span className="font-medium text-foreground/80">{speakerName(turn.speaker, viewer, brand)}</span>
      <span>{translated ? `Translated from ${language}` : language}</span>
      {turn.at && <time className="font-mono tabular-nums" dateTime={turn.at}>{time.format(new Date(turn.at))}</time>}
    </div>
    <div className={cn(
      'rounded-2xl px-3.5 py-2 text-[0.9375rem] leading-relaxed [overflow-wrap:anywhere] whitespace-pre-wrap',
      mine ? 'rounded-tr-md bg-primary text-primary-foreground' : 'rounded-tl-md bg-muted',
    )}>
      {translated && <p lang={turn.translation.language}>{turn.translation.text}</p>}
      <p lang={turn.language} className={cn(translated && 'mt-1.5 border-t border-foreground/10 pt-1.5 text-sm text-muted-foreground')}>
        {turn.text}
      </p>
    </div>
    {!mine && turn.translation?.status === 'failed' &&
      <span className="px-1 text-xs text-muted-foreground">Translation unavailable for this line.</span>}
  </li>;
}

/**
 * The call transcript, newest at the bottom. The preview is the phrase still being spoken.
 * @param {{ turns?: object[], viewer: 'rep' | 'customer', languages: Record<string, string>,
 *   preview?: string, previewLanguage?: string, emptyText: string, className?: string, brand?: string }} props
 */
export function Transcript({ turns, viewer, languages, preview, previewLanguage, emptyText, className, brand }) {
  const box = useRef(null);
  useEffect(() => {
    box.current?.scrollTo({ top: box.current.scrollHeight, behavior: 'smooth' });
  }, [turns?.length, preview]);

  return <div ref={box} className={cn('overflow-y-auto overscroll-contain', className)}>
    {!turns?.length && !preview
      ? <p className="grid h-full place-items-center px-6 py-10 text-center text-sm text-muted-foreground text-balance">{emptyText}</p>
      : <ol className="flex flex-col gap-4 p-4 sm:p-6" role="log" aria-label="Conversation" aria-live="polite">
        {turns?.map(turn => <Turn key={turn.id} turn={turn} viewer={viewer} languages={languages} brand={brand} />)}
        {preview && <li className="ml-auto flex max-w-[85%] items-center gap-2 rounded-2xl border border-dashed px-3.5 py-2 text-sm text-muted-foreground animate-caption-in" lang={previewLanguage}>
          <span className="size-1.5 shrink-0 animate-pulse rounded-full bg-info" aria-hidden="true" />{preview}
        </li>}
      </ol>}
  </div>;
}

/** Type a turn. Listens for "use this reply" from Agent assist. Retries keep the same turn id. */
export function Composer({ call, language, maxChars, placeholder, onSent }) {
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const turnId = useRef(null);
  const input = useRef(null);

  useEffect(() => {
    function fill(event) {
      setDraft(event.detail);
      turnId.current = null;
      input.current?.focus();
    }
    window.addEventListener(USE_REPLY_EVENT, fill);
    return () => window.removeEventListener(USE_REPLY_EVENT, fill);
  }, []);

  async function send(event) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || sending) return;
    turnId.current ??= crypto.randomUUID();
    setSending(true);
    setError('');
    try {
      await sendTurn(call, { id: turnId.current, text, language });
      turnId.current = null;
      setDraft('');
      await onSent();
    } catch (problem) {
      setError(problem.status ? problem.message : 'Sending took too long. Press send again to retry.');
    } finally {
      setSending(false);
    }
  }

  return <form onSubmit={send} className="flex flex-col gap-2">
    <div className="flex items-center gap-2 rounded-xl border bg-background p-1.5 pl-3.5 shadow-xs transition-[border-color,box-shadow] focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/30">
      <label htmlFor="turn" className="sr-only">{placeholder}</label>
      <input ref={input} id="turn" autoComplete="off" placeholder={placeholder} value={draft} maxLength={maxChars}
        className="h-8 min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
        onChange={event => { setDraft(event.target.value); turnId.current = null; }} />
      <Button type="submit" size="icon-sm" className="rounded-lg" disabled={!draft.trim() || sending} aria-label="Send">
        {sending ? <LoaderCircle className="animate-spin" /> : <ArrowUp />}
      </Button>
    </div>
    {error && <p className="px-1 text-xs text-destructive" role="alert">{error}</p>}
  </form>;
}

const TRANSLATION_NOTE = {
  paused: 'Translation paused, reconnecting…',
  busy: 'Spoken translation is at capacity. Retrying shortly; translated text still shows.',
  unavailable: 'Spoken translation is not available for this language. Captions are still translated.',
};

/**
 * Shown when the two people speak different languages: the consent notice and the "Hear translation" switch.
 * @param {{ session: { translating: boolean, voice: object, captions: object }, className?: string }} props
 */
export function TranslationBar({ session, className }) {
  const { translating, voice, captions } = session;
  if (!translating) return null;
  const note = TRANSLATION_NOTE[captions.translationStatus];
  return <div className={cn('flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground', className)}>
    <span>This call is translated live by Google Gemini.</span>
    <label className="inline-flex cursor-pointer items-center gap-2 font-medium text-foreground">
      <Checkbox checked={voice.hearTranslation} onCheckedChange={checked => voice.setHearTranslation(checked === true)} />
      Hear translation
    </label>
    {note && <span role="status" className="text-warning">{note}</span>}
  </div>;
}
