import { useEffect, useState } from 'react';

const RECONNECT_MS = 1500;
// Stop sending if the connection falls this far behind, rather than let audio pile up in memory.
const MAX_BUFFERED_BYTES = 256000;

/**
 * Stream one side of the voice call to the server for live captions. Each finished phrase is saved as a turn
 * by the server; the preview shows the phrase still being spoken. Reconnects whenever the stream ends mid-call.
 * @param {{ code: string, token: string } | null} call
 * @param {MediaStream | null} stream the call's microphone stream (owned by the voice call)
 * @param {string} language
 * @param {boolean} enabled
 * @param {() => void} onSaved
 */
export function useLiveCaptions(call, stream, language, enabled, onSaved) {
  const [preview, setPreview] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    if (!call || !stream || !enabled) return;
    let stopped = false;
    let socket;
    let retry;
    const context = new AudioContext();
    const ready = context.audioWorklet.addModule('/pcm-worklet.js').then(() => {
      const processor = new AudioWorkletNode(context, 'capture-pcm');
      context.createMediaStreamSource(stream).connect(processor).connect(context.destination);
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
      const current = socket;
      current.onopen = () => current.send(JSON.stringify({ token: call.token, language, rate: context.sampleRate }));
      current.onmessage = event => {
        const data = JSON.parse(event.data);
        if (data.type === 'ready') {
          current.ready = true;
          setError('');
        } else if (data.type === 'interim') {
          setPreview(data.text);
        } else if (data.type === 'saved') {
          setPreview('');
          onSaved();
        } else if (data.type === 'error') {
          current.final = data.final;
          setError(data.message);
        }
      };
      current.onclose = () => {
        if (stopped || current.final || current !== socket) return;
        retry = setTimeout(open, RECONNECT_MS);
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
    };
  }, [call, stream, language, enabled, onSaved]);

  return { preview, error };
}
