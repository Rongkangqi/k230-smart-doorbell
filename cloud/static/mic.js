// A mono 16 kHz WebAudio context supplies fixed 80 ms signed PCM messages.
class Packets extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new Int16Array(1280);
    this.used = 0;
  }
  process(inputs) {
    const channel = inputs[0]?.[0];
    if (channel)
      for (const sample of channel) {
        this.frame[this.used++] = Math.max(-1, Math.min(1, sample)) * 32767;
        if (this.used === this.frame.length) {
          this.port.postMessage(this.frame.buffer);
          this.used = 0;
        }
      }
    return true;
  }
}
registerProcessor("packets", Packets);
