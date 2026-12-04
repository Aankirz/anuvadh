class CapturePcm extends AudioWorkletProcessor {
  constructor() {
    super();
    this.chunk = new Int16Array(1024);
    this.used = 0;
    this.port.onmessage = ({ data }) => {
      if (data !== 'flush') return;
      this.finished = true;
      if (this.used) {
        const tail = this.chunk.slice(0, this.used);
        this.port.postMessage(tail.buffer, [tail.buffer]);
      }
      this.port.postMessage('flushed');
    };
  }

  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input || this.finished) return true;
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
