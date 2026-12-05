// Converts microphone audio to 16-bit mono PCM chunks of 1024 samples (2048 bytes) for live captions.
class CapturePcm extends AudioWorkletProcessor {
  constructor() {
    super();
    this.chunk = new Int16Array(1024);
    this.used = 0;
  }

  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input) return true;
    for (const sample of input) {
      this.chunk[this.used++] = Math.round(Math.max(-1, Math.min(1, sample)) * 32767);
      if (this.used === this.chunk.length) {
        this.port.postMessage(this.chunk.buffer, [this.chunk.buffer]);
        this.chunk = new Int16Array(1024);
        this.used = 0;
      }
    }
    return true;
  }
}

registerProcessor('capture-pcm', CapturePcm);
