"""ALSA 48 kHz stereo <-> signed LE mono 16 kHz, 80 ms per packet."""

import logging
import queue
import subprocess
import threading
import time

import numpy as np

ARGS = [
    "-q",
    "-D",
    "hw:0,0",
    "-t",
    "raw",
    "-f",
    "S16_LE",
    "-c",
    "2",
    "-r",
    "48000",
    "--buffer-time=100000",
]
PACKET = 2560


class Audio:
    def __init__(self):
        self.packets = queue.Queue(5)
        threading.Thread(target=self._playback, daemon=True).start()

    def play(self, data):
        try:
            self.packets.put(data, timeout=0.15)
        except queue.Full:
            logging.getLogger(__name__).warning("Late audio dropped")

    def _playback(self):
        # Own a single PCM device. Feed silence during short network gaps.
        while True:
            data = self.packets.get()
            try:
                with subprocess.Popen(["aplay", *ARGS], stdin=subprocess.PIPE) as player:
                    gaps = 0
                    while True:
                        mono = np.frombuffer(data, dtype="<i2")
                        player.stdin.write(np.repeat(mono, 6).tobytes())
                        player.stdin.flush()
                        try:
                            data = self.packets.get(timeout=0.025)
                            gaps = 0
                        except queue.Empty:
                            gaps += 1
                            if gaps >= 4:
                                break
                            data = bytes(PACKET // 2)
            except OSError:
                logging.getLogger(__name__).exception("ALSA playback")
                time.sleep(0.25)

    def bell(self, volume=70):
        for hz in [784, 659]:
            t = np.arange(5600) / 16000
            sample = np.sin(2 * np.pi * hz * t) * np.exp(-7 * t) * (4600 * volume / 70)
            self.play(sample.astype("<i2").tobytes())

    @staticmethod
    def listen():
        proc = subprocess.Popen(["arecord", *ARGS], stdout=subprocess.PIPE)
        try:
            while True:
                data = proc.stdout.read(PACKET * 6)
                if len(data) != PACKET * 6:
                    break
                left = np.frombuffer(data, dtype="<i2")[::2]
                yield left.reshape(-1, 3).mean(axis=1).astype("<i2").tobytes()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
