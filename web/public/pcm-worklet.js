// Converts microphone audio to 16-bit mono PCM chunks of 4800 samples (100 ms at 48 kHz, 9600 bytes) for live
// captions: the chunk size Google recommends and the one Chirp 3 was measured with.
class CapturePcm extends AudioWorkletProcessor {
  constructor() {
    super();
    this.chunk = new Int16Array(4800);
    this.used = 0;
  }

  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input) return true;
    for (const sample of input) {
      this.chunk[this.used++] = Math.round(Math.max(-1, Math.min(1, sample)) * 32767);
      if (this.used === this.chunk.length) {
        this.port.postMessage(this.chunk.buffer, [this.chunk.buffer]);
        this.chunk = new Int16Array(4800);
        this.used = 0;
      }
    }
    return true;
  }
}

registerProcessor('capture-pcm', CapturePcm);
