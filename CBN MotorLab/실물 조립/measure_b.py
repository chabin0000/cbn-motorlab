"""Supervised 8 V starting and stopping thresholds, using the Pico data CDC port."""

import csv
import time
from datetime import datetime
from pathlib import Path

from serial import Serial

from measure_a import stationary

CPR = 1328.45
START_MS = 1500
STEP_MS = 800


def moving(samples):
    # The forward direction in experiment A is negative encoder travel.
    start = samples[0]
    for previous, current in zip(samples, samples[1:]):
        if current[1] >= previous[1]:
            start = current
        elif current[0] - start[0] >= 250 and start[1] - current[1] >= CPR / 4:
            return True
    return False


def stopped(samples):
    last_ms, last_count = samples[-1]
    for ms, count in reversed(samples):
        if count != last_count:
            return False
        if last_ms - ms >= 500:
            return True
    return False


def trial(port, log, kind, repeat, duties):
    initial = stationary(port)
    port.reset_input_buffer()
    duration = START_MS if kind == "up" else 6000
    port.write(f"RUN {duties[0]} 8 {duration}\n".encode())
    started = None
    step_start = None
    samples = []
    index = 0
    next_ping = 0
    waiting = False
    result = None
    deadline = time.monotonic() + duration / 1000 + 1
    try:
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now >= next_ping:
                port.write(b"PING\n")
                next_ping = now + 0.09
            line = port.readline()
            if not line:
                continue
            fields = line.decode("ascii").strip().split(",")
            event = fields[0]
            if event == "STOP":
                if fields[1] == "DONE" and kind == "up" and samples:
                    result = moving(samples)
                    break
                if fields[1] == "USER" and result is not None:
                    break
                raise RuntimeError(line)
            if event == "REJECT":
                raise RuntimeError(line)
            if event == "START":
                started = step_start = int(fields[1])
                samples = [(started, initial)]
                log.writerow([kind, repeat, 0, event, duties[0], initial, "", ""])
            elif event == "STEP":
                index += 1
                step_start = int(fields[1])
                if not waiting or int(fields[2]) != duties[index]:
                    raise RuntimeError(line)
                samples = [(step_start, int(fields[3]))]
                waiting = False
                log.writerow([kind, repeat, step_start - started, event, duties[index], fields[3], "", ""])
            elif event == "DATA" and started is not None:
                _, ms, duty, count, volts, amps = fields
                ms, count = int(ms), int(count)
                if int(duty) != duties[index] or not 7.65 <= float(volts) <= 8.15 or not -0.2 <= float(amps) <= 1.2:
                    raise RuntimeError(line)
                if ms - samples[-1][0] > 150 or count > samples[-1][1] + 4:
                    raise RuntimeError(f"Unexpected sensor reading: {line}")
                samples.append((ms, count))
                log.writerow([kind, repeat, ms - started, event, duty, count, volts, amps])
                if kind == "down" and not waiting:
                    if stopped(samples):
                        if index == 0:
                            raise RuntimeError("20% did not start")
                        result = duties[index]
                        port.write(b"STOP\n")
                        waiting = True
                    elif ms - step_start >= STEP_MS:
                        if index == 0 and not moving(samples):
                            raise RuntimeError("20% did not start")
                        if index + 1 >= len(duties):
                            raise RuntimeError("No confirmed stop at last step")
                        port.write(f"DOWN {duties[index + 1]}\n".encode())
                        waiting = True
        else:
            raise RuntimeError("Timeout")
    finally:
        port.write(b"STOP\n")
    final = stationary(port)
    print(kind, repeat, duties[index], result, "counts", final - initial, flush=True)
    time.sleep(0.5)
    return result


def main():
    folder = Path(__file__).parent / datetime.now().strftime("B-8V-%Y%m%d-%H%M%S")
    folder.mkdir()
    print(folder.name, flush=True)
    with (
        (folder / "samples.csv").open("x", encoding="utf-8-sig", newline="") as data,
        (folder / "thresholds.csv").open("x", encoding="utf-8-sig", newline="") as output,
        Serial("COM6", timeout=0.04, write_timeout=0.1) as port,
    ):
        log = csv.writer(data)
        log.writerow(["test", "repeat", "ms", "event", "duty_pct", "count", "voltage_V", "current_A"])
        results = csv.writer(output)
        results.writerow(["repeat", "start_pct", "stop_pct"])
        for upper in range(5, 21, 5):
            if trial(port, log, "up", 0, [upper]):
                break
        else:
            raise RuntimeError("No start at 20%")
        coarse = trial(port, log, "down", 0, [20, 15, 10, 5, 0])
        print("COARSE", upper, coarse, flush=True)
        lower = upper - 5
        ceiling = coarse + 5
        steps = [20] + [value for value in range(ceiling, coarse - 1, -1) if value < 20]
        for repeat in range(1, 6):
            for start in range(max(1, lower), 21):
                if trial(port, log, "up", repeat, [start]):
                    break
            else:
                raise RuntimeError("No start at 20%")
            stop = trial(port, log, "down", repeat, steps)
            results.writerow([repeat, start, stop])
            output.flush()
            data.flush()


if __name__ == "__main__":
    main()
