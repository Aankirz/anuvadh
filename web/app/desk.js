'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import AgentAssist from './assist';
import { request } from './api';
import { useMicrophone } from './microphone';

const DEMO_TURNS = {
  'kn-IN': ['ನನ್ನ ಆರ್ಡರ್ ಬಂದಿಲ್ಲ.', 'ನನಗೆ ಹಣ ಮರುಪಾವತಿ ಸಿಗುತ್ತದೆಯೇ?'],
  'te-IN': ['నా ఆర్డర్ ఇంకా రాలేదు.', 'నా డబ్బు తిరిగి వస్తుందా?'],
};

function Brand({ role }) {
  return <header className="masthead"><div className="masthead-inner">
    <div className="identity"><span className="mark" aria-hidden="true"><i /><i /><i /><i /></span> Anuvadh</div>
    <span className="workspace">{role === 'rep' ? 'QuickBite Support' : 'QuickBite Customer'}</span>
  </div></header>;
}


export default function CallDesk({ role }) {
  const rep = role === 'rep';
  const storageKey = 'anuvadh-call-' + role;
  const [config, setConfig] = useState(null);
  const [configError, setConfigError] = useState('');
  const [selected, setSelected] = useState('');
  const [supportKey, setSupportKey] = useState('');
  const [joinCode, setJoinCode] = useState('');
  const [call, setCall] = useState(null);
  const [state, setState] = useState(null);
  const activeCode = useRef(null);
  const transcript = useRef(null);
  const messageInput = useRef(null);
  const [language, setLanguage] = useState(rep ? 'en-IN' : 'kn-IN');
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [connection, setConnection] = useState('');
  const [copyStatus, setCopyStatus] = useState('');

  function loadConfig() {
    setConfigError('');
    request('/config').then(data => {
      setConfig(data);
      setSelected(data.customers[0]?.id ?? '');
    }).catch(() => setConfigError('The demo server could not be reached.'));
  }

  useEffect(() => {
    loadConfig();
    setJoinCode(new URLSearchParams(location.search).get('code') ?? '');
    try {
      const previous = JSON.parse(sessionStorage.getItem(storageKey));
      if (previous) {
        activeCode.current = previous.code;
        setCall(previous);
        setLanguage(previous.language);
      }
    } catch {
      sessionStorage.removeItem(storageKey);
    }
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
    let ended = false;
    let timer;
    async function poll() {
      try {
        await refresh();
      } catch (problem) {
        if (ended) return;
        if (problem.status === 404 || problem.status === 403) {
          sessionStorage.removeItem(storageKey);
          activeCode.current = null;
          setCall(null);
          setState(null);
          setError(problem.message);
          return;
        }
        setConnection('Connection interrupted. Reconnecting…');
      }
      if (!ended) timer = setTimeout(poll, 800);
    }
    void poll();
    return () => { ended = true; clearTimeout(timer); };
  }, [call, refresh, storageKey]);

  const mic = useMicrophone(call, language, () => { void refresh().catch(() => {}); });
  const turnCount = state?.turns.length;
  useEffect(() => {
    if (transcript.current) transcript.current.scrollTop = transcript.current.scrollHeight;
  }, [turnCount, mic.preview]);

  async function connect(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const data = await request(rep ? '/calls' : '/join', {
        body: rep ? { customer_id: selected, support_key: supportKey } : { code: joinCode },
      });
      sessionStorage.setItem(storageKey, JSON.stringify(data));
      setLanguage(data.language);
      setState(null);
      activeCode.current = data.code;
      setCall(data);
      setSupportKey('');
      setCopyStatus('');
    } catch (problem) {
      setError(problem.message);
    } finally {
      setBusy(false);
    }
  }

  async function send(text, speaker = role, turnLanguage = language) {
    if (!text.trim() || submitting) return;
    setSubmitting(true);
    setError('');
    try {
      await request('/calls/' + call.code + '/turns', {
        token: call.token, body: { id: crypto.randomUUID(), text, speaker, language: turnLanguage },
      });
      setDraft(current => current === text ? '' : current);
      await refresh();
    } catch (problem) {
      setError(problem.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function submitCaseAction(body) {
    await request('/calls/' + call.code + '/actions', { token: call.token, body });
    await refresh();
  }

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

  function leave() {
    sessionStorage.removeItem(storageKey);
    activeCode.current = null;
    setCall(null);
    setState(null);
    setDraft('');
    setError('');
    setConnection('');
  }

  const mode = config?.mode;
  const languages = config?.languages ?? {};
  const demoLanguage = state?.customer_language ?? call?.customer?.language;
  const demoTurns = DEMO_TURNS[demoLanguage] ?? DEMO_TURNS['kn-IN'];
  const micBusy = mic.stage !== 'idle';
  const recording = mic.stage === 'recording';
  const customerTurn = state?.turns.findLast(turn => turn.speaker === 'customer');

  function useReply(text) {
    setDraft(text);
    messageInput.current?.focus();
  }

  return <>
    <Brand role={role} />
    <main className={rep ? 'main' : 'main customer-main'}>
      <div className="page-heading"><div><h1>{rep ? 'Support desk' : 'Customer call'}</h1>
        <p>{rep ? 'Read the conversation, check Agent assist, then reply to the customer.' : 'Join your QuickBite support representative.'}</p></div>
        {mode && <span className="mode"><span className="dot" />{mode === 'cloud' ? 'Google Cloud' : 'Local demo'}</span>}
      </div>
      {configError && <div className="notice" role="alert">{configError} <button onClick={loadConfig}>Retry</button></div>}
      {!call ? <form className="panel setup" onSubmit={connect}>
        <h2>{rep ? 'Start a demo call' : 'Enter your call code'}</h2>
        {rep ? <>
          <label>Demo customer<select value={selected} onChange={e => setSelected(e.target.value)} required>
            {!config && <option value="">Loading customers…</option>}
            {config?.customers.map(customer => <option key={customer.id} value={customer.id}>
              {customer.name} · {customer.city} · {languages[customer.language]}
            </option>)}
          </select></label>
          {mode === 'cloud' && <label>Support access key<input type="password" autoComplete="off" value={supportKey}
            onChange={e => setSupportKey(e.target.value)} required /></label>}
        </> : <label>Call code<input className="code-input" placeholder="ABCDEFG2" maxLength={8} autoComplete="off"
          autoCapitalize="characters" value={joinCode} onChange={e => setJoinCode(e.target.value.toUpperCase())} required /></label>}
        <button className="primary" disabled={busy || !config || (rep ? !selected : joinCode.length !== 8)}>
          {busy ? 'Connecting…' : rep ? 'Start call' : 'Join call'}</button>
        {error && <p className="error" role="alert">{error}</p>}
      </form> : <>
        <section className="panel call-bar" aria-label="Call details">
          <div><strong>{rep ? call.customer.name : 'Connected to QuickBite'}</strong>
            <p>{rep ? (state?.customer_joined ? 'Customer connected' : 'Waiting for customer to join') : mode === 'cloud' ? 'Your microphone is off until you start speaking.' : 'Type a turn to add it to the call.'}</p></div>
          <div className="call-actions">
            {rep && <><div className="join-code"><span>Call code</span><strong>{call.code}</strong></div>
              <button type="button" onClick={copyLink}>Copy join link</button></>}
            <button type="button" onClick={leave} disabled={micBusy || submitting}>Leave call</button>
          </div>
        </section>
        {copyStatus && <p className="notice" role="status">{copyStatus}</p>}
        {connection && <p className="notice" role="status">{connection}</p>}
        <div className={rep ? 'desk-grid' : ''}>
          <section className="panel transcript">
            <div className="panel-title"><h2>Conversation</h2></div>
            <div className="turns" ref={transcript} role="log" aria-label="Transcript turns" aria-live="polite">
              {!state?.turns.length && !mic.preview && <p className="empty">Conversation turns will appear here.</p>}
              {state?.turns.map(turn => <article className={'turn ' + turn.speaker} key={turn.id}>
                <div><strong>{turn.speaker === role ? 'You' : turn.speaker === 'rep' ? 'QuickBite Support' : 'Customer'}</strong>
                  <small>{languages[turn.language]}</small></div><p lang={turn.language}>{turn.text}</p>
              </article>)}
              {mic.preview && <p className="interim" lang={language}>{mic.preview}</p>}
            </div>
            <div className="compose">
              <div><h3>{rep ? 'Reply to the customer' : 'Message support'}</h3>
                {rep && <p className="muted compose-help">Your replies appear in the conversation on the customer’s phone.</p>}</div>
              <div className="voice-row">
                <label>{mode === 'cloud' ? 'Speaking language' : 'Turn language'}<select value={language} disabled={micBusy} onChange={e => setLanguage(e.target.value)}>
                  {Object.entries(languages).map(([tag, name]) => <option key={tag} value={tag}>{name}</option>)}
                </select></label>
                {mode === 'cloud' && <button type="button" className={recording ? 'recording' : 'primary'}
                  disabled={micBusy && !recording} onClick={recording ? () => mic.stop() : mic.start}>
                  {recording ? 'Finish speaking' : mic.stage === 'connecting' ? 'Connecting mic…'
                    : mic.stage === 'finishing' ? 'Saving turn…' : 'Start speaking'}
                </button>}
              </div>
              <form className="turn-form" onSubmit={e => { e.preventDefault(); void send(draft); }}>
                <label className="sr-only" htmlFor="turn">{rep ? 'Type your reply' : 'Type your message'}</label>
                <input ref={messageInput} id="turn" placeholder={rep ? 'Type your reply…' : 'Type your message…'}
                  value={draft} onChange={e => setDraft(e.target.value)} maxLength={config?.max_turn_chars} />
                <button type="submit" className="primary" disabled={!draft.trim() || submitting || micBusy}>
                  {submitting ? 'Sending…' : rep ? 'Send reply' : 'Send message'}</button>
              </form>
              {mode === 'local' && rep && <div className="demo-actions">
                <button disabled={submitting} onClick={() => send(demoTurns[0], 'customer', demoLanguage)}>Play missing-order turn</button>
                <button disabled={submitting} onClick={() => send(demoTurns[1], 'customer', demoLanguage)}>Play refund follow-up</button>
              </div>}
              {recording && <p className="muted compose-help" role="status">Listening through pauses. Tap Finish speaking when done.</p>}
              {mic.notice && <p className="muted compose-help" role="status">{mic.notice}</p>}
              {(error || mic.error) && <p className="error" role="alert">{error || mic.error}</p>}
              {mic.recovered && <section className="reply-draft">
                <h3>Captured before the interruption</h3><p>{mic.recovered}</p>
                <button type="button" disabled={!!draft.trim()} onClick={() => {
                  useReply(mic.recovered);
                  mic.dismissRecovery();
                }}>Use captured text</button>
              </section>}
            </div>
          </section>
          {rep && <AgentAssist lookup={state?.lookup} mode={mode} customerTurn={customerTurn}
            onUseReply={useReply} canUseReply={!draft.trim() && !submitting && !micBusy && !state?.assist_pending}
            pending={submitting || state?.assist_pending} records={state?.case_actions} onAction={submitCaseAction} />}
        </div>
      </>}
    </main>
  </>;
}
