import { useEffect, useRef, useState } from 'react';

export function useMicrophone(call, language, onSaved) {
  const active = useRef(null);
  const [stage, setStage] = useState('idle');
  const [preview, setPreview] = useState('');
  const [error, setError] = useState('');
  const [recovered, setRecovered] = useState('');
  const [notice, setNotice] = useState('');

  function release(recording) {
    clearTimeout(recording.timer);
    clearTimeout(recording.flushTimer);
    recording.stream?.getTracks().forEach(track => track.stop());
    if (recording.context && recording.context.state !== 'closed') {
      void recording.context.close().catch(() => {});
    }
  }

  function dispose(recording) {
    if (active.current !== recording) return false;
    active.current = null;
    release(recording);
    recording.socket?.close();
    return true;
  }

  useEffect(() => {
    setStage('idle');
    setPreview('');
    setRecovered('');
    setError('');
    setNotice('');
    return () => { if (active.current) dispose(active.current); };
  }, [call?.code]);

  function stop(atLimit = false) {
    const recording = active.current;
    if (!recording?.processor || recording.stopping || recording.socket?.readyState !== WebSocket.OPEN) return;
    recording.stopping = true;
    recording.atLimit = atLimit;
    clearTimeout(recording.timer);
    setStage('finishing');
    recording.flushTimer = setTimeout(recording.sendStop, 300);
    recording.processor.port.postMessage('flush');
  }

  async function start() {
    if (active.current || !call) return;
    setError('');
    setNotice('');
    setPreview('');
    setRecovered('');
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext) {
      setError('Open the demo over HTTPS to use your microphone.');
      return;
    }
    const recording = {};
    active.current = recording;
    setStage('connecting');

    function finish(message = '') {
      if (!dispose(recording)) return;
      setStage('idle');
      setPreview('');
      setError(message);
      if (message && recording.preview) setRecovered(recording.preview);
    }

    try {
      recording.context = new AudioContext();
      const resume = recording.context.resume();
      const microphone = navigator.mediaDevices.getUserMedia({ audio: {
        channelCount: 1, echoCancellation: true, noiseSuppression: true,
      } });
      recording.stream = await microphone;
      if (active.current !== recording) {
        release(recording);
        return;
      }
      for (const track of recording.stream.getAudioTracks()) {
        track.addEventListener('ended', () => finish('The microphone disconnected. You can still use any text it captured.'));
      }
      await resume;
      await recording.context.audioWorklet.addModule('/pcm-worklet.js');
      if (active.current !== recording) return;
      const socketUrl = new URL('/api/calls/' + call.code + '/audio', location.href);
      socketUrl.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
      const socket = new WebSocket(socketUrl);
      recording.socket = socket;
      recording.timer = setTimeout(() => finish('The microphone timed out while connecting. Try again.'), 12000);
      recording.sendStop = () => {
        if (active.current !== recording || recording.stopSent || socket.readyState !== WebSocket.OPEN) return;
        recording.stopSent = true;
        socket.send('stop');
        release(recording);
        recording.timer = setTimeout(() => finish('Couldn’t save the recording. You can still use any text it captured.'), 28000);
      };
      socket.onopen = () => socket.send(JSON.stringify({
        token: call.token, language, rate: recording.context.sampleRate, id: crypto.randomUUID(),
      }));
      socket.onmessage = event => {
        const data = JSON.parse(event.data);
        if (active.current !== recording) return;
        if (data.type === 'ready') {
          clearTimeout(recording.timer);
          try {
            const source = recording.context.createMediaStreamSource(recording.stream);
            const processor = new AudioWorkletNode(recording.context, 'capture-pcm');
            recording.processor = processor;
            processor.port.onmessage = ({ data: chunk }) => {
              if (chunk === 'flushed') {
                recording.sendStop();
              } else if (socket.readyState === WebSocket.OPEN && !recording.stopSent) {
                if (socket.bufferedAmount > 256000) finish('The microphone connection is too slow.');
                else socket.send(chunk);
              }
            };
            source.connect(processor).connect(recording.context.destination);
            setStage('recording');
            recording.maxSeconds = data.max_seconds;
            recording.timer = setTimeout(() => stop(true), data.max_seconds * 1000);
          } catch {
            finish('Could not connect the microphone. Check your device and try again.');
          }
        } else if (data.type === 'interim') {
          recording.preview = data.text;
          setPreview(data.text);
        } else if (data.type === 'notice') {
          setNotice(data.message);
        } else if (data.type === 'saved') {
          finish();
          if (recording.atLimit) setNotice((message) => [
            message, `The ${recording.maxSeconds}-second turn was saved. Start speaking to continue.`,
          ].filter(Boolean).join(' '));
          onSaved();
        } else if (data.type === 'error') {
          finish(data.message);
        }
      };
      socket.onerror = () => finish('The microphone connection failed.');
      socket.onclose = () => finish('The microphone disconnected.');
    } catch (problem) {
      finish(problem.name === 'NotAllowedError'
        ? 'Microphone access was denied. Allow access in your browser or type a message.'
        : 'The microphone could not start. Check your device or type a message.');
    }
  }
  return { start, stop, stage, preview, error, recovered, notice, dismissRecovery: () => setRecovered('') };
}
