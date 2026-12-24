"""The bridge's model and the fast pump, joined by a line and a light that a test can disturb."""

from wl_xarcade.bridge.fast_pump import MS, FastPump

from wl_xarcade.bridge.policy import BridgeState, Inputs, tick
from wl_xarcade.bridge.protocol import Dose, Heartbeat, Hello, Reward, Session, State


class Rig:
    def __init__(self, seed=0, stall_at=(), light=lambda now, lit: lit, line=lambda now, high: high, boot=77):
        self.s, self.pump = BridgeState.reset(boot=boot), FastPump(seed, stall_at)
        self.light, self.line = light, line
        self.now, self.seq, self.high, self.beats = 0, 0, False, True
        self.pulses, self.said, self.most_owed = [], [], 0
        self.log = []                   # (inputs, outputs) of each tick

    def tick(self, msg=None, **more):
        if msg is None and self.beats and self.now % (250 * MS) == 0:
            msg = Heartbeat()
        self.seq += msg is not None
        lit = self.pump.step(self.now, self.line(self.now, self.high))
        inp = Inputs(self.now, rx=None if msg is None else (self.seq & 0xFFFF, msg),
                     witness_high=not self.light(self.now, lit), **more)
        self.s, out = tick(self.s, inp)
        self.log.append((inp, out))
        if out.dose_mcu and not self.high:
            self.pulses.append(self.now)
        self.high = out.dose_mcu
        self.most_owed = max(self.most_owed, self.s.owed)
        self.said += [(self.now, m) for m in out.tx]
        self.now += 100
        return out.tx

    def run(self, ms):
        for _ in range(round(ms * 10)):
            self.tick()
        return self

    def open(self):
        self.tick(Hello())
        self.tick(Session(True))
        self.tick(Heartbeat())
        return self.run(700)

    def dose(self, number, k):
        return self.tick(Dose(number, k))[0]

    def results(self):
        return [m for _, m in self.said if isinstance(m, Reward) and m.reward]

    def state(self):
        return [m for _, m in self.said if isinstance(m, State)][-1]
