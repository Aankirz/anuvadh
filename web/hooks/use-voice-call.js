import { useCallback, useEffect, useRef, useState } from 'react';
import { request } from '@/lib/api';

// Public STUN only: calls between networks that block direct connections would also need a TURN server.
const ICE_SERVERS = [{ urls: ['stun:stun.l.google.com:19302', 'stun:stun1.l.google.com:19302'] }];
const ICE_GATHER_MS = 2500;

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
  return navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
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
 */
class CancelledSetup extends Error {}

export function useVoiceCall(call, role, voice) {
  const session = useRef(null);
  // Bumped on every close, so a setup still waiting for the microphone knows it was cancelled.
  const generation = useRef(0);
  const audio = useRef(null);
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
    session.current = { connection, stream: microphone, attempt };
    microphone.getTracks().forEach(track => connection.addTrack(track, microphone));
    connection.ontrack = event => {
      if (audio.current) audio.current.srcObject = event.streams[0];
      setRemoteStream(event.streams[0]);
    };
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

  function toggleMute() {
    const next = !muted;
    session.current?.stream.getAudioTracks().forEach(track => { track.enabled = !next; });
    setMuted(next);
  }

  const incoming = role === 'customer' && voice?.state === 'ringing' && !session.current;
  return { stage, incoming, stream, remoteStream, muted, error, audio, start, answer, hangUp, toggleMute };
}
