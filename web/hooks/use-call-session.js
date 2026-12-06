'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { request } from '@/lib/api';
import { useLiveCaptions } from '@/hooks/use-live-captions';
import { useVoiceCall } from '@/hooks/use-voice-call';

const POLL_MS = 800;
const ENDED_STATUSES = new Set([401, 403, 404]);

function useConfig() {
  const [config, setConfig] = useState(null);
  const [error, setError] = useState('');
  const load = useCallback(() => {
    setError('');
    request('/config').then(setConfig).catch(() => setError('The server could not be reached.'));
  }, []);
  useEffect(load, [load]);
  return { config, error, retry: load };
}

/** The call this tab is in: kept across reloads, refreshed by polling, newest snapshot wins. */
function useCall(role) {
  const storageKey = 'anuvadh-call-' + role;
  const [call, setCall] = useState(null);
  const [state, setState] = useState(null);
  const [connection, setConnection] = useState('');
  const [ended, setEnded] = useState('');
  const activeCode = useRef(null);

  useEffect(() => {
    try {
      const previous = JSON.parse(sessionStorage.getItem(storageKey));
      // A join link for a different call wins over the call this tab was in before.
      const linked = new URLSearchParams(location.search).get('code')?.toUpperCase();
      if (previous && linked && linked !== previous.code) {
        sessionStorage.removeItem(storageKey);
      } else if (previous) {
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

/** Everything one side of the call needs: config, call state, the voice call and its live captions. */
export function useCallSession(role) {
  const { config, error: configError, retry } = useConfig();
  const desk = useCall(role);
  const [chosenLanguage, setLanguage] = useState(null);
  const language = chosenLanguage ?? desk.call?.language ?? 'en-IN';
  const listenerLanguage = desk.state?.languages?.[role === 'rep' ? 'customer' : 'rep'];
  const translating = Boolean(listenerLanguage) && listenerLanguage !== language;
  const voice = useVoiceCall(desk.call, role, desk.state?.voice, translating);
  const { refresh } = desk;
  const onSaved = useCallback(() => { void refresh().catch(() => {}); }, [refresh]);
  const captions = useLiveCaptions(
    desk.call, voice.stream, language, config?.mode === 'cloud', onSaved, voice.translation, listenerLanguage,
  );
  useEffect(() => setLanguage(null), [desk.call?.code]);

  const leave = useCallback(() => {
    if (['calling', 'connecting', 'active'].includes(voice.stage)) void voice.hangUp();
    // Free the customer's place on the server, so they can join again from another tab or phone.
    if (role === 'customer' && desk.call) {
      void request(`/calls/${desk.call.code}/leave`, { token: desk.call.token, body: {} }).catch(() => {});
    }
    desk.leave();
  }, [role, voice, desk]);

  return { config, configError, retryConfig: retry, desk, voice, captions, language, setLanguage, translating, leave };
}

export function sendTurn(call, body) {
  return request('/calls/' + call.code + '/turns', { token: call.token, body });
}

export function recordAction(call, body) {
  return request('/calls/' + call.code + '/actions', { token: call.token, body });
}
