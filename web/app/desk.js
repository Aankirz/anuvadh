'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import AgentAssist from './assist';
import { request } from './api';
import { useLiveCaptions } from './captions';
import { useVoiceCall } from './voice';

const POLL_MS = 800;
const ENDED_STATUSES = new Set([401, 403, 404]);

function Brand({ role }) {
  return <header className="masthead"><div className="masthead-inner">
    <div className="identity"><span className="mark" aria-hidden="true"><i /><i /><i /><i /></span> Anuvadh</div>
    <span className="workspace">{role === 'rep' ? 'QuickBite Support' : 'QuickBite Customer'}</span>
  </div></header>;
}

function useCallState(role) {
  const storageKey = 'anuvadh-call-' + role;
  const [call, setCall] = useState(null);
  const [state, setState] = useState(null);
  const [connection, setConnection] = useState('');
  const [ended, setEnded] = useState('');
  const activeCode = useRef(null);

  useEffect(() => {
    try {
      const previous = JSON.parse(sessionStorage.getItem(storageKey));
      if (previous) {
        activeCode.current = previous.code;
        setCall(previous);
      }
    } catch {
      sessionStorage.removeItem(storageKey);
    }
  }, [storageKey]);

  const enter = useCallback(data => {
    sessionStorage.setItem(storageKey, JSON.stringify(data));
    activeCode.current = data.code;
    setState(null);
    setEnded('');
    setCall(data);
  }, [storageKey]);

  const leave = useCallback((message = '') => {
    sessionStorage.removeItem(storageKey);
    activeCode.current = null;
    setCall(null);
    setState(null);
    setConnection('');
    setEnded(message);
  }, [storageKey]);

  const refresh = useCallback(async () => {
    if (!call) return;
    const next = await request('/calls/' + call.code, { token: call.token });
    if (activeCode.current !== call.code) return;
    setState(current => (!current || next.version >= current.version ? next : current));
    setConnection('');
  }, [call]);

  useEffect(() => {
    if (!call) return;
    let stopped = false;
    let timer;
    async function poll() {
      try {
        await refresh();
      } catch (problem) {
        if (stopped) return;
        if (ENDED_STATUSES.has(problem.status)) return leave(problem.message);
        setConnection('Connection interrupted. Reconnecting…');
      }
      if (!stopped) timer = setTimeout(poll, POLL_MS);
    }
    void poll();
    return () => { stopped = true; clearTimeout(timer); };
  }, [call, refresh, leave]);

  return { call, state, connection, ended, enter, leave, refresh };
}

function SetupForm({ rep, config, onEnter, ended }) {
  const [selected, setSelected] = useState('');
  const [supportKey, setSupportKey] = useState('');
  const [joinCode, setJoinCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(ended);
  const customer = selected || config.customers[0]?.id || '';

  useEffect(() => setJoinCode(new URLSearchParams(location.search).get('code') ?? ''), []);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      onEnter(await request(rep ? '/calls' : '/join', {
        body: rep ? { customer_id: customer, support_key: supportKey } : { code: joinCode },
      }));
    } catch (problem) {
      setError(problem.message);
    } finally {
      setBusy(false);
    }
  }

  return <form className="panel setup" onSubmit={submit}>
    <h2>{rep ? 'Start a support call' : 'Enter your call code'}</h2>
    {rep ? <>
      <label>Customer<select value={customer} onChange={e => setSelected(e.target.value)} required>
        {config.customers.map(row => <option key={row.id} value={row.id}>
          {row.name} · {row.city} · {config.languages[row.language] ?? row.language}
        </option>)}
      </select></label>
      {config.mode === 'cloud' && <label>Support access key<input type="password" autoComplete="off"
        value={supportKey} onChange={e => setSupportKey(e.target.value)} required /></label>}
    </> : <label>Call code<input className="code-input" placeholder="ABCDEFG2" maxLength={config.code_length}
      autoComplete="off" autoCapitalize="characters" value={joinCode}
      onChange={e => setJoinCode(e.target.value.toUpperCase())} required /></label>}
    <button className="primary" disabled={busy || (rep ? !customer : joinCode.length !== config.code_length)}>
      {busy ? 'Connecting…' : rep ? 'Open call' : 'Join call'}</button>
    {error && <p className="error" role="alert">{error}</p>}
  </form>;
}

function LanguagePicker({ label, value, onChange, languages, disabled }) {
  return <label>{label}<select value={value} disabled={disabled} onChange={e => onChange(e.target.value)}>
    {Object.entries(languages).map(([tag, name]) => <option key={tag} value={tag}>{name}</option>)}
  </select></label>;
}

function Turns({ turns, role, languages, preview, previewLanguage }) {
  const box = useRef(null);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [turns?.length, preview]);
  return <div className="turns" ref={box} role="log" aria-label="Conversation" aria-live="polite">
    {!turns?.length && !preview && <p className="empty">The conversation will appear here as you talk.</p>}
    {turns?.map(turn => <article className={'turn ' + turn.speaker} key={turn.id}>
      <div><strong>{turn.speaker === role ? 'You' : turn.speaker === 'rep' ? 'QuickBite Support' : 'Customer'}</strong>
        <small>{languages[turn.language]}</small></div><p lang={turn.language}>{turn.text}</p>
    </article>)}
    {preview && <p className="interim" lang={previewLanguage}>{preview}</p>}
  </div>;
}

function Composer({ call, language, maxChars, label, onSent }) {
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const turnId = useRef(null);
  const input = useRef(null);

  useEffect(() => {
    function fill(event) {
      setDraft(event.detail);
      input.current?.focus();
    }
    window.addEventListener('anuvadh:use-reply', fill);
    return () => window.removeEventListener('anuvadh:use-reply', fill);
  }, []);

  async function send(event) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || sending) return;
    turnId.current ??= crypto.randomUUID();
    setSending(true);
    setError('');
    try {
      await request('/calls/' + call.code + '/turns', {
        token: call.token, body: { id: turnId.current, text, language },
      });
      turnId.current = null;
      setDraft('');
      await onSent();
    } catch (problem) {
      setError(problem.message);
    } finally {
      setSending(false);
    }
  }

  return <form className="turn-form" onSubmit={send}>
    <label className="sr-only" htmlFor="turn">{label}</label>
    <input ref={input} id="turn" placeholder={label + '…'} value={draft} maxLength={maxChars}
      onChange={e => { setDraft(e.target.value); turnId.current = null; }} />
    <button type="submit" className="primary" disabled={!draft.trim() || sending}>{sending ? 'Sending…' : 'Send'}</button>
    {error && <p className="error" role="alert">{error}</p>}
  </form>;
}

function VoiceButtons({ voice, rep, canCall }) {
  const onCall = ['calling', 'connecting', 'active'].includes(voice.stage);
  return <div className="voice-buttons">
    {voice.incoming && <>
      <button type="button" className="primary" onClick={voice.answer}>Answer</button>
      <button type="button" className="hangup" onClick={voice.hangUp}>Decline</button>
    </>}
    {rep && !onCall && <button type="button" className="primary" disabled={!canCall} onClick={voice.start}>
      {voice.stage === 'ended' ? 'Call again' : 'Call customer'}</button>}
    {onCall && <>
      <button type="button" aria-pressed={voice.muted} onClick={voice.toggleMute}>{voice.muted ? 'Unmute' : 'Mute'}</button>
      <button type="button" className="hangup" onClick={voice.hangUp}>Hang up</button>
    </>}
  </div>;
}

function callStatus(voice, rep, customerJoined) {
  if (voice.incoming) return 'QuickBite Support is calling you';
  if (voice.stage === 'calling') return rep ? 'Ringing the customer…' : 'Calling…';
  if (voice.stage === 'connecting') return 'Connecting…';
  if (voice.stage === 'active') return 'On call';
  if (voice.stage === 'ended') return 'Call ended';
  if (rep) return customerJoined ? 'Customer is ready for your call' : 'Waiting for the customer to join';
  return 'Waiting for QuickBite Support to call you';
}

function RepDesk({ config, desk, voice, captions, language, setLanguage }) {
  const { call, state } = desk;
  const customerTurn = state?.turns.findLast(turn => turn.speaker === 'customer');
  const [copyStatus, setCopyStatus] = useState('');

  async function copyLink() {
    const url = new URL('/customer/', location.href);
    url.searchParams.set('code', call.code);
    try {
      await navigator.clipboard.writeText(url.href);
      setCopyStatus('Link copied');
    } catch {
      setCopyStatus('Open /customer/ on the other device and enter the call code.');
    }
  }

  return <>
    <section className="panel call-bar" aria-label="Call details">
      <div><strong>{call.customer.name}</strong>
        <p role="status">{callStatus(voice, true, state?.customer_joined)}</p></div>
      <div className="call-actions">
        <div className="join-code"><span>Call code</span><strong>{call.code}</strong></div>
        <button type="button" onClick={copyLink}>Copy join link</button>
        <LanguagePicker label="You speak" value={language} onChange={setLanguage} languages={config.languages} />
        <VoiceButtons voice={voice} rep canCall={state?.customer_joined} />
        <button type="button" onClick={() => { void voice.hangUp(); desk.leave(); }}>Leave</button>
      </div>
    </section>
    {copyStatus && <p className="notice" role="status">{copyStatus}</p>}
    {(voice.error || captions.error) && <p className="notice" role="alert">{voice.error || captions.error}</p>}
    <div className="desk-grid">
      <section className="panel transcript">
        <div className="panel-title"><h2>Conversation</h2></div>
        <Turns turns={state?.turns} role="rep" languages={config.languages} preview={captions.preview} previewLanguage={language} />
        <div className="compose">
          <Composer call={call} language={language} maxChars={config.max_turn_chars} label="Type a reply to the customer"
            onSent={desk.refresh} />
        </div>
      </section>
      <AgentAssist lookup={state?.lookup} mode={config.mode} customerTurn={customerTurn}
        pending={state?.assist_pending} records={state?.case_actions}
        onUseReply={text => window.dispatchEvent(new CustomEvent('anuvadh:use-reply', { detail: text }))}
        onAction={async body => {
          await request('/calls/' + call.code + '/actions', { token: call.token, body });
          await desk.refresh();
        }} />
    </div>
  </>;
}

function CustomerCall({ config, desk, voice, captions, language, setLanguage }) {
  const { call, state } = desk;
  const recent = state?.turns.slice(-4);
  return <section className="panel call-card" aria-label="Call with QuickBite Support">
    <div className={'call-avatar ' + voice.stage} aria-hidden="true"><span className="mark"><i /><i /><i /><i /></span></div>
    <h2>QuickBite Support</h2>
    <p role="status">{callStatus(voice, false)}</p>
    <VoiceButtons voice={voice} rep={false} />
    <LanguagePicker label="I speak" value={language} onChange={setLanguage} languages={config.languages}
      disabled={voice.stage === 'active'} />
    {(voice.error || captions.error) && <p className="error" role="alert">{voice.error || captions.error}</p>}
    <div className="captions">
      <h3>Live captions</h3>
      <Turns turns={recent} role="customer" languages={config.languages} preview={captions.preview} previewLanguage={language} />
    </div>
    {config.mode === 'local' && <div className="compose">
      <p className="muted compose-help">Live captions need Google Cloud mode. Type what you would say instead.</p>
      <Composer call={call} language={language} maxChars={config.max_turn_chars} label="Type what you would say"
        onSent={desk.refresh} />
    </div>}
    <button type="button" className="link-button" onClick={() => { void voice.hangUp(); desk.leave(); }}>Leave call</button>
  </section>;
}

export default function CallDesk({ role }) {
  const rep = role === 'rep';
  const [config, setConfig] = useState(null);
  const [configError, setConfigError] = useState('');
  const desk = useCallState(role);
  const [language, setLanguage] = useState(null);
  const voice = useVoiceCall(desk.call, role, desk.state?.voice);
  const spokenLanguage = language ?? desk.call?.language ?? 'en-IN';
  const onSaved = useCallback(() => { void desk.refresh().catch(() => {}); }, [desk.refresh]);
  const captions = useLiveCaptions(desk.call, voice.stream, spokenLanguage, config?.mode === 'cloud', onSaved);

  const loadConfig = useCallback(() => {
    setConfigError('');
    request('/config').then(setConfig).catch(() => setConfigError('The server could not be reached.'));
  }, []);
  useEffect(loadConfig, [loadConfig]);
  useEffect(() => setLanguage(null), [desk.call?.code]);

  const view = { config, desk, voice, captions, language: spokenLanguage, setLanguage };
  return <>
    <Brand role={role} />
    <audio ref={voice.audio} autoPlay />
    <main className={rep ? 'main' : 'main customer-main'}>
      <div className="page-heading"><div><h1>{rep ? 'Support desk' : 'Call support'}</h1>
        <p>{rep ? 'Talk to the customer, follow Agent assist, and record what you did.' : 'Talk to QuickBite Support from this page.'}</p></div>
        {config && <span className="mode"><span className="dot" />{config.mode === 'cloud' ? 'Google Cloud' : 'Local'}</span>}
      </div>
      {configError && <div className="notice" role="alert">{configError} <button onClick={loadConfig}>Retry</button></div>}
      {desk.connection && <p className="notice" role="status">{desk.connection}</p>}
      {!config ? !configError && <p className="muted">Loading…</p>
        : !desk.call ? <SetupForm rep={rep} config={config} onEnter={desk.enter} ended={desk.ended} />
          : rep ? <RepDesk {...view} /> : <CustomerCall {...view} />}
    </main>
  </>;
}
