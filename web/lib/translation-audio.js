// Gemini Live Translate speaks 16-bit mono PCM at 24 kHz.
const TRANSLATION_RATE = 24000;
// After a gap, start this far ahead so the next chunks (100 ms apart, with network jitter) play without breaks.
const CUSHION_SECONDS = 0.12;
// Never fall further behind the speaker than this; older audio is dropped instead.
const MAX_QUEUED_SECONDS = 2;

/**
 * An outgoing call track that carries the speaker's words as interpreted by Gemini.
 * Silent until translated audio arrives; chunks play back to back in arrival order.
 */
export function createTranslationOutput() {
  const context = new AudioContext();
  const destination = context.createMediaStreamDestination();
  let playAt = 0;

  function play(buffer) {
    const samples = new Int16Array(buffer);
    if (!samples.length) return;
    const audio = context.createBuffer(1, samples.length, TRANSLATION_RATE);
    const channel = audio.getChannelData(0);
    for (let i = 0; i < samples.length; i += 1) channel[i] = samples[i] / 32768;
    const source = context.createBufferSource();
    source.buffer = audio;
    source.connect(destination);
    if (playAt < context.currentTime) playAt = context.currentTime + CUSHION_SECONDS;
    if (playAt - context.currentTime > MAX_QUEUED_SECONDS) return;
    source.start(playAt);
    playAt += audio.duration;
  }

  return {
    stream: destination.stream,
    play,
    close: () => void context.close().catch(() => {}),
  };
}
