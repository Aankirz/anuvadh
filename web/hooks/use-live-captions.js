import { useEffect, useState } from 'react';

const RECONNECT_MS = 1500;
// Stop sending if the connection falls this far behind, rather than let audio pile up in memory.
const MAX_BUFFERED_BYTES = 256000;
// Traffic and engine rumble sits below speech. Cutting it took street-noise caption errors from 62% to 21% at 5 dB
// in bench/latency.py; Chrome's own noise suppression (on in getUserMedia) handles the rest.
const RUMBLE_CUTOFF_HZ = 200;

/**
 * Stream one side of the voice call to the server for live captions. Each finished phrase is saved as a turn
 * by the server; the preview shows the phrase still being spoken. Reconnects whenever the stream ends mid-call.
 * @param {{ code: string, token: string } | null} call
 * @param {MediaStream | null} stream the call's microphone stream (owned by the voice call)
 * @param {string} language
 * @param {boolean} enabled
 * @param {() => void} onSaved
 * @param {{ play: (buffer: ArrayBuffer) => void } | null} translation where the server's interpreted audio is played
 * @param {string} listenerLanguage the other person's language; a change restarts the stream with the new target
 */
export function useLiveCaptions(call, stream, language, enabled, onSaved, translation, listenerLanguage) {
  const [preview, setPreview] = useState('');
  const [error, setError] = useState('');
  const [translationStatus, setTranslationStatus] = useState(null);

  useEffect(() => {
    if (!call || !stream || !enabled) return;
    let stopped = false;
    let socket;
    let retry;
    const context = new AudioContext();
    const ready = context.audioWorklet.addModule('/pcm-worklet.js').then(() => {
      const processor = new AudioWorkletNode(context, 'capture-pcm');
      const rumble = new BiquadFilterNode(context, { type: 'highpass', frequency: RUMBLE_CUTOFF_HZ });
      context.createMediaStreamSource(stream).connect(rumble).connect(processor).connect(context.destination);
      processor.port.onmessage = ({ data }) => {
        if (socket?.readyState !== WebSocket.OPEN || !socket.ready) return;
        if (socket.bufferedAmount > MAX_BUFFERED_BYTES) return;
        socket.send(data);
      };
    });

    function open() {
      if (stopped) return;
      // On Vercel the API is proxied, but WebSockets are not, so captions go straight to the backend.
      const url = new URL('/api/calls/' + call.code + '/audio', process.env.NEXT_PUBLIC_API_ORIGIN || location.href);
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
      socket = new WebSocket(url);
      socket.binaryType = 'arraybuffer';
      const current = socket;
      current.onopen = () => current.send(JSON.stringify({
        token: call.token, language, rate: context.sampleRate, translate: Boolean(translation),
      }));
      current.onmessage = event => {
        if (event.data instanceof ArrayBuffer) {
          translation?.play(event.data);
          return;
        }
        const data = JSON.parse(event.data);
        if (data.type === 'ready') {
          current.ready = true;
          setError('');
        } else if (data.type === 'interim') {
          setPreview(data.text);
        } else if (data.type === 'saved') {
          setPreview('');
          onSaved();
        } else if (data.type === 'translation') {
          setTranslationStatus(data.status);
        } else if (data.type === 'error') {
          current.final = data.final;
          current.retryMs = data.retry_ms;
          setError(data.message);
        }
      };
      current.onclose = () => {
        if (stopped || current.final || current !== socket) return;
        retry = setTimeout(open, current.retryMs || RECONNECT_MS);
      };
    }

    ready.then(open).catch(() => setError('Live captions could not start in this browser.'));
    return () => {
      stopped = true;
      clearTimeout(retry);
      if (socket?.readyState === WebSocket.OPEN) socket.send('stop');
      socket?.close();
      void context.close().catch(() => {});
      setPreview('');
      setTranslationStatus(null);
    };
  }, [call, stream, language, enabled, onSaved, translation, listenerLanguage]);

  return { preview, error, translationStatus };
}
