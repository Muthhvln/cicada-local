import time

import numpy as np

from cicada.pipeline import FramePump


class FakePipeline:
    def __init__(self, delay: float = 0.0) -> None:
        self.frames: list[np.ndarray] = []
        self.delay = delay

    def feed(self, frame: np.ndarray) -> None:
        if self.delay:
            time.sleep(self.delay)
        self.frames.append(np.array(frame, copy=True))


def frame(value: float) -> np.ndarray:
    return np.full(4, value, dtype=np.float32)


def test_pump_processes_every_frame_in_order():
    pipeline = FakePipeline()
    pump = FramePump(pipeline, max_frames=256)  # ample backlog for a burst
    for i in range(100):
        pump.push(frame(i))
    pump.close()

    assert pump.dropped == 0
    assert [int(f[0]) for f in pipeline.frames] == list(range(100))


def test_pump_drops_oldest_when_inference_is_behind():
    pipeline = FakePipeline(delay=0.01)
    pump = FramePump(pipeline, max_frames=2)
    for i in range(20):
        pump.push(frame(i))
    pump.close()

    assert pump.dropped > 0
    assert len(pipeline.frames) < 20
    # The newest frame always survives the drop-oldest policy.
    assert int(pipeline.frames[-1][0]) == 19


def test_processing_errors_do_not_kill_the_worker():
    class Flaky:
        def __init__(self) -> None:
            self.calls = 0

        def feed(self, _frame: np.ndarray) -> None:
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("transient")

    pipeline = Flaky()
    pump = FramePump(pipeline)
    pump.push(frame(1))
    pump.push(frame(2))
    pump.close()
    assert pipeline.calls == 2
