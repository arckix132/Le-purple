/* Métronome Web Audio : ordonnanceur à anticipation (les clics sont programmés sur l'horloge audio,
   pas sur setTimeout), accent sur le 1, nombre de mesures, boucle, tap tempo. */
export class Metronome {
  constructor({ onBeat = () => {}, onStop = () => {} } = {}) {
    this.bpm = 90;
    this.beatsPerBar = 4;
    this.bars = 0;        // 0 = sans fin
    this.loop = true;
    this.onBeat = onBeat;
    this.onStop = onStop;
    this.ctx = null;
    this.timer = null;
    this.taps = [];
  }

  get running() { return this.timer !== null; }

  start() {
    if (this.running) return;
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) throw new Error("Web Audio indisponible dans ce navigateur");
    this.ctx = this.ctx || new AC();
    this.ctx.resume();
    this.beat = 0;
    this.nextTime = this.ctx.currentTime + 0.06;
    this.timer = setInterval(() => this._schedule(), 25);
    this._schedule();
  }

  stop() {
    if (!this.running) return;
    clearInterval(this.timer);
    this.timer = null;
    this.onStop();
  }

  toggle() { this.running ? this.stop() : this.start(); return this.running; }

  _schedule() {
    while (this.nextTime < this.ctx.currentTime + 0.12) {
      const total = this.bars > 0 ? this.bars * this.beatsPerBar : Infinity;
      if (this.beat >= total) {
        if (this.loop) this.beat = 0;
        else { this.stop(); return; }
      }
      const inBar = this.beat % this.beatsPerBar;
      this._click(this.nextTime, inBar === 0);
      const bar = Math.floor(this.beat / this.beatsPerBar) + 1;
      const delay = Math.max(0, (this.nextTime - this.ctx.currentTime) * 1000);
      setTimeout(() => this.onBeat(inBar, bar), delay);
      this.nextTime += 60 / this.bpm;
      this.beat += 1;
    }
  }

  _click(time, accent) {
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.frequency.value = accent ? 1760 : 1100;
    gain.gain.setValueAtTime(accent ? 0.5 : 0.28, time);
    gain.gain.exponentialRampToValueAtTime(0.0001, time + 0.05);
    osc.connect(gain).connect(this.ctx.destination);
    osc.start(time);
    osc.stop(time + 0.06);
  }

  /** Tap tempo : moyenne des derniers intervalles ; on repart de zéro après 2 s sans tap. */
  tap(now = performance.now()) {
    if (this.taps.length && now - this.taps[this.taps.length - 1] > 2000) this.taps = [];
    this.taps.push(now);
    this.taps = this.taps.slice(-6);
    if (this.taps.length < 2) return null;
    const gaps = this.taps.slice(1).map((t, i) => t - this.taps[i]);
    const avg = gaps.reduce((a, b) => a + b, 0) / gaps.length;
    return Math.round(Math.min(240, Math.max(40, 60000 / avg)));
  }
}

/** Durée de n mesures à 4 temps : 16 mesures à 140 BPM = 27,4 s. */
export function barsDuration(bars, bpm) {
  if (!bars || !bpm) return 0;
  return bars * 4 * 60 / bpm;
}

export function formatDuration(seconds) {
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
