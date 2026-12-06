import { useCallback, useEffect, useRef, useState } from 'react';
import { request } from '@/lib/api';
import { createOriginalVolume, createTranslationOutput, isSpeech, ORIGINAL_UNDER_TRANSLATION } from '@/lib/translation-audio';

// Public STUN only: calls between networks that block direct connections would also need a TURN server.
const ICE_SERVERS = [{ urls: ['stun:stun.l.google.com:19302', 'stun:stun1.l.google.com:19302'] }];
const ICE_GATHER_MS = 2500;
const LISTEN_MS = 100;
// Keep counting as interpreted speech through the short pauses between interpreted phrases.
const HOLD_MS = 1200;
// Gemini's voice is clean, so any sound on the interpreted track is speech.
const INTERPRETED_LEVEL = 0.01;

function levelMeter(context, stream) {
  const analyser = context.createAnalyser();
  context.createMediaStreamSource(stream).connect(analyser);
  const samples = new Float32Array(analyser.fftSize);
  return () => {
    analyser.getFloatTimeDomainData(samples);
    return Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length);
  };
}

/**
 * On a translated call, keep the speaker's own voice near silent under the interpreter (see createOriginalVolume).
 * @param {MediaStream} interpreted the other person's words as spoken by Gemini
 * @param {{ current: HTMLAudioElement | null }} original the element playing the other person's own voice
 * @param {{ current: boolean }} translating languages differ and the listener wants the translation
 * Returns a stop function.
 */
function quietOriginalWhileTranslating(interpreted, original, translating) {
  const context = new AudioContext();
  const interpretedLevel = levelMeter(context, interpreted);
  const volumeFor = createOriginalVolume();
  let originalStream = null;
  let originalLevel = () => 0;
  let lastInterpreted = -Infinity;
  const timer = setInterval(() => {
    const element = original.current;
    if (element?.srcObject && element.srcObject !== originalStream) {
      originalStream = element.srcObject;
      originalLevel = levelMeter(context, originalStream);
    }
    if (interpretedLevel() > INTERPRETED_LEVEL) lastInterpreted = Date.now();
    const volume = volumeFor({
      translating: translating.current, speaking: isSpeech(originalLevel()),
      interpreting: Date.now() - lastInterpreted < HOLD_MS, elapsedMs: LISTEN_MS,
    });
    if (element) element.volume = volume;
  }, LISTEN_MS);
  return () => { clearInterval(timer); void context.close().catch(() => {}); };
}

function gatheredDescription(connection) {
  return new Promise(resolve => {
    const done = () => resolve(connection.localDescription.sdp);
    if (connection.iceGatheringState === 'complete') return done();
    const timer = setTimeout(done, ICE_GATHER_MS);
    connection.addEventListener('icegatheringstatechange', () => {
      if (connection.iceGatheringState === 'complete') {
        clearTimeout(timer);
        done();
      }
    });
  });
}

function openMicrophone() {
  if (!navigator.mediaDevices?.getUserMedia) {
    return Promise.reject(Object.assign(new Error('Open the app over HTTPS to use your microphone.'), { name: 'Insecure' }));
  }
  return navigator.mediaDevices.getUserMedia({
    // voiceIsolation is Chrome's stronger, speech-only filter; browsers without it ignore the setting.
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true, voiceIsolation: true },
  });
}

function micProblem(problem) {
  if (problem.name === 'NotAllowedError') return 'Microphone access was denied. Allow it in your browser to join the call.';
  if (problem.name === 'Insecure') return problem.message;
  return problem.message || 'The call could not start. Check your microphone and try again.';
}

/**
 * The browser-to-browser voice call. The server only relays the offer, the answer and hang-ups (via polling);
 * audio goes directly between the two browsers.
 * @param {{ code: string, token: string } | null} call
 * @param {'rep' | 'customer'} role
 * @param {{ state: string, attempt: number, offer?: string, answer?: string, ended_by?: string } | undefined} voice
 * @param {boolean} translating the two sides speak different languages
 */
class CancelledSetup extends Error {}

export function useVoiceCall(call, role, voice, translating) {
  const session = useRef(null);
  // Bumped on every close, so a setup still waiting for the microphone knows it was cancelled.
  const generation = useRef(0);
  const audio = useRef(null);
  const translationAudio = useRef(null);
  const [hearTranslation, setHearTranslation] = useState(true);
  const hearing = useRef(true);
  const [translation, setTranslation] = useState(null);
  const [stage, setStage] = useState('idle');
  const [stream, setStream] = useState(null);
  const [remoteStream, setRemoteStream] = useState(null);
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState('');

  const close = useCallback((nextStage = 'idle') => {
    const current = session.current;
    session.current = null;
    generation.current += 1;
    current?.connection.close();
    current?.stream.getTracks().forEach(track => track.stop());
    current?.translation.close();
    current?.stopQuieting?.();
    if (translationAudio.current) translationAudio.current.srcObject = null;
    setTranslation(null);
    setStream(null);
    setRemoteStream(null);
    setMuted(false);
    setStage(nextStage);
  }, []);

  useEffect(() => () => close(), [call?.code, close]);

  const connect = useCallback(async attempt => {
    const started = generation.current;
    const microphone = await openMicrophone();
    if (generation.current !== started) {
      microphone.getTracks().forEach(track => track.stop());
      throw new CancelledSetup();
    }
    const connection = new RTCPeerConnection({ iceServers: ICE_SERVERS });
    const translation = createTranslationOutput();
    session.current = { connection, stream: microphone, attempt, translation };
    // Track 1 is the speaker's own voice, track 2 their voice interpreted by Gemini. Both sides add them in this order.
    microphone.getTracks().forEach(track => connection.addTrack(track, microphone));
    translation.stream.getTracks().forEach(track => connection.addTrack(track, translation.stream));
    connection.ontrack = event => {
      const [stream] = event.streams.length ? event.streams : [new MediaStream([event.track])];
      if (connection.getTransceivers().indexOf(event.transceiver) === 1) {
        translationAudio.current ??= new Audio();
        translationAudio.current.srcObject = stream;
        void translationAudio.current.play().catch(() => {});
        if (session.current?.connection === connection) {
          session.current.stopQuieting?.();
          session.current.stopQuieting = quietOriginalWhileTranslating(stream, audio, hearing);
        }
        return;
      }
      if (audio.current) {
        // Quiet from the first word: the volume check only starts once the interpreted track arrives.
        audio.current.volume = hearing.current ? ORIGINAL_UNDER_TRANSLATION : 1;
        audio.current.srcObject = stream;
      }
      setRemoteStream(stream);
    };
    setTranslation(translation);
    connection.onconnectionstatechange = () => {
      if (session.current?.connection !== connection) return;
      if (connection.connectionState === 'connected') setStage('active');
      if (connection.connectionState === 'failed') {
        setError('The call connection failed. The other device may be on a network that blocks calls.');
        close();
      }
    };
    setStream(microphone);
    return connection;
  }, [close]);

  const signal = useCallback(body => request('/calls/' + call.code + '/voice', { token: call.token, body }), [call]);

  const start = useCallback(async () => {
    setError('');
    setStage('calling');
    try {
      const connection = await connect(null);
      await connection.setLocalDescription(await connection.createOffer());
      const sdp = await gatheredDescription(connection);
      // Hung up while the connection was being prepared: do not ring the customer.
      if (session.current?.connection !== connection) return;
      const { attempt } = await signal({ kind: 'offer', sdp });
      if (session.current?.connection === connection) session.current.attempt = attempt;
    } catch (problem) {
      if (problem instanceof CancelledSetup) return;
      setError(micProblem(problem));
      close();
    }
  }, [connect, signal, close]);

  const answer = useCallback(async () => {
    setError('');
    setStage('connecting');
    try {
      const connection = await connect(voice.attempt);
      await connection.setRemoteDescription({ type: 'offer', sdp: voice.offer });
      await connection.setLocalDescription(await connection.createAnswer());
      await signal({ kind: 'answer', sdp: await gatheredDescription(connection) });
    } catch (problem) {
      if (problem instanceof CancelledSetup) return;
      setError(micProblem(problem));
      close();
    }
  }, [connect, signal, close, voice]);

  const hangUp = useCallback(async () => {
    close('ended');
    await signal({ kind: 'hangup' }).catch(() => {});
  }, [close, signal]);

  useEffect(() => {
    const current = session.current;
    if (!voice || !current || current.attempt !== voice.attempt) return;
    if (voice.state === 'ended') {
      close('ended');
    } else if (role === 'rep' && voice.state === 'active' && voice.answer && !current.answered) {
      current.answered = true;
      setStage('connecting');
      current.connection.setRemoteDescription({ type: 'answer', sdp: voice.answer })
        .catch(() => { setError('The call could not connect. Try calling again.'); void hangUp(); });
    }
  }, [voice, role, close, hangUp]);

  useEffect(() => {
    hearing.current = hearTranslation && translating;
    if (audio.current) audio.current.volume = hearing.current ? ORIGINAL_UNDER_TRANSLATION : 1;
    if (translationAudio.current) translationAudio.current.muted = !hearTranslation;
  }, [hearTranslation, translating, remoteStream, translation]);

  function toggleMute() {
    const next = !muted;
    session.current?.stream.getAudioTracks().forEach(track => { track.enabled = !next; });
    setMuted(next);
  }

  const incoming = role === 'customer' && voice?.state === 'ringing' && !session.current;
  return {
    stage, incoming, stream, remoteStream, muted, error, audio, start, answer, hangUp, toggleMute,
    translation, hearTranslation, setHearTranslation,
  };
}
