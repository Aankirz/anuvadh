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

// On a translated call the listener hears the interpreter; the speaker's own voice stays just audible underneath.
// It used to play at full volume until the interpreter started (about 3 s later), so listeners heard every
// sentence twice, first in a language they don't speak.
export const ORIGINAL_UNDER_TRANSLATION = 0.03;
// If this much of the other person's speech gets no interpretation (translation busy or down), play the original.
export const UNTRANSLATED_FALLBACK_MS = 8000;

/**
 * How loud the speaker's own voice plays, tick by tick.
 * @returns {(tick: { translating: boolean, speaking: boolean, interpreting: boolean, elapsedMs: number }) => number}
 */
export function createOriginalVolume() {
  let untranslatedMs = 0;
  return ({ translating, speaking, interpreting, elapsedMs }) => {
    if (!translating) return 1;
    if (interpreting) untranslatedMs = 0;
    else if (speaking) untranslatedMs += elapsedMs;
    return untranslatedMs >= UNTRANSLATED_FALLBACK_MS ? 1 : ORIGINAL_UNDER_TRANSLATION;
  };
}
