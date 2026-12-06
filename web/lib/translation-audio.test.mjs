import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createOriginalVolume, isSpeech, ORIGINAL_UNDER_TRANSLATION, UNTRANSLATED_FALLBACK_MS } from './translation-audio.js';

const tick = { elapsedMs: 100, speaking: false, interpreting: false };

test('on a translated call the original voice is near silent from the first word', () => {
  const volume = createOriginalVolume();
  assert.equal(volume({ ...tick, translating: true, speaking: true }), ORIGINAL_UNDER_TRANSLATION);
});

test('on a same-language call the original voice plays at full volume', () => {
  assert.equal(createOriginalVolume()({ ...tick, translating: false, speaking: true }), 1);
});

test('the original comes back if the interpreter stays silent while the other person talks', () => {
  const volume = createOriginalVolume();
  let level;
  for (let ms = 0; ms < UNTRANSLATED_FALLBACK_MS; ms += 100) level = volume({ ...tick, translating: true, speaking: true });
  assert.equal(level, 1);
  assert.equal(volume({ ...tick, translating: true, interpreting: true }), ORIGINAL_UNDER_TRANSLATION);
});

test('short untranslated sounds spread over a long call never bring the original back', () => {
  const volume = createOriginalVolume();
  for (let i = 0; i < 60; i += 1) {
    for (let j = 0; j < 3; j += 1) volume({ ...tick, translating: true, speaking: true });
    volume({ ...tick, translating: true, interpreting: true });
  }
  assert.equal(volume({ ...tick, translating: true, speaking: true }), ORIGINAL_UNDER_TRANSLATION);
});

test('steady background noise is not counted as the other person talking', () => {
  assert.equal(isSpeech(0.02), false);
  assert.equal(isSpeech(0.1), true);
});

test('a male voice that starts 5 s late does not bring the original back', () => {
  const volume = createOriginalVolume();
  let level;
  for (let ms = 0; ms < 5000; ms += 100) level = volume({ ...tick, translating: true, speaking: true });
  assert.equal(level, ORIGINAL_UNDER_TRANSLATION);
});
