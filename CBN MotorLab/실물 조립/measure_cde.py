"""Supervised 6 s trials. Run one batch per physical supply setting."""

import argparse
import csv
import random
import time
from datetime import datetime
from pathlib import Path

from serial import Serial

from measure_a import stationary

CPR = 1328.45
FREQUENCIES = (500, 1000, 2000, 4000, 8000)


def record(port, voltage, hz, duty, capture, writer):
    port.reset_input_buffer()
    command = f"MEASURE {duty} {round(voltage * 1000)} {hz} {int(capture)}\n"
    port.write(command.encode("ascii"))
    deadline = time.monotonic() + 7
    next_ping = 0
    origin = None
    previous_ms = previous_count = 0
    pulse_us = []
    try:
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now >= next_ping:
                port.write(b"PING\n")
                next_ping = now + 0.1
            line = port.readline()
            if not line:
                continue
            fields = line.decode("ascii").strip().split(",")
            if fields[0] == "START":
                origin = int(fields[1])
                previous_count = int(fields[3])
                writer.writerow([0, previous_count, "", "", "", "", ""])
            elif fields[0] == "WAVE":
                pulse_us = list(map(int, fields[1:]))
            elif fields[0] == "SAMPLE" and origin is not None:
                _, stamp, pct, count, volts, amps, measured = fields
                ms, count = int(stamp) - origin, int(count)
                if int(pct) != duty or not 0 < ms - previous_ms <= 60:
                    raise RuntimeError(f"Timing or duty: {line}")
                if not voltage - 0.35 <= float(volts) <= voltage + 0.15 or not -0.2 <= float(amps) <= 1.2:
                    raise RuntimeError(f"Supply: {line}")
                rpm = 60000 * (previous_count - count) / (CPR * (ms - previous_ms))
                writer.writerow([ms, count, round(rpm, 3), int(measured) - origin, volts, amps,
                                 round(float(volts) * float(amps), 6)])
                previous_ms, previous_count = ms, count
            elif fields[0] == "STOP" and fields[1] == "DONE" and previous_ms >= 6000:
                return pulse_us
            elif fields[0] in ("REJECT", "STOP"):
                raise RuntimeError(line)
        raise RuntimeError("No completion response")
    finally:
        port.write(b"STOP\n")


def plan(voltage):
    rng = random.Random(2512)
    for block in range(1, 6):
        if voltage == 8:
            settings = [(hz, 60) for hz in FREQUENCIES] + [(2000, 100)]
            rng.shuffle(settings)
        else:
            settings = [(2000, 60)]
        for hz, duty in settings:
            yield block, hz, duty


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("voltage", type=float, choices=[5, 6.5, 8])
    parser.add_argument("--loopback", action="store_true")
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--folder", type=Path, default=Path(__file__).parent / "CDE")
    args = parser.parse_args()
    batch = list(plan(args.voltage))
    if not 1 <= args.first <= len(batch):
        parser.error("Invalid trial number")
    folder = args.folder
    folder.mkdir(exist_ok=True)
    batch_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    with (
        Serial("COM6", timeout=0.04, write_timeout=0.1) as port,
        (folder / f"runs-{batch_id}.csv").open("x", encoding="utf-8-sig", newline="") as log,
    ):
        runs = csv.writer(log)
        runs.writerow(["voltage_set", "trial", "block", "hz_set", "duty_set", "file", "started",
                       "stopped_count", "pulse_us"])
        for number, (block, hz, duty) in enumerate(batch, 1):
            if number < args.first:
                continue
            stationary(port, args.voltage)
            name = f"{batch_id}-{args.voltage:g}V-{number:02d}-{hz}Hz-{duty}pct.csv"
            print(f"START {number}/{len(batch)} {args.voltage:g}V {hz}Hz {duty}%", flush=True)
            started = datetime.now().isoformat(timespec="seconds")
            capture = args.loopback and duty == 60
            with (folder / name).open("x", encoding="utf-8-sig", newline="") as data:
                writer = csv.writer(data)
                writer.writerow(["ms", "count", "rpm", "meter_ms", "V", "A", "W"])
                pulse = record(port, args.voltage, hz, duty, capture, writer)
            stopped = stationary(port, args.voltage)
            runs.writerow([args.voltage, number, block, hz, duty, name, started, stopped,
                           " ".join(map(str, pulse))])
            log.flush()
            print(f"DONE {number}/{len(batch)} {pulse}", flush=True)
            if capture and len(pulse) != 16:
                raise RuntimeError("No GP8 pulse trace")
            if number < len(batch):
                time.sleep(2)


if __name__ == "__main__":
    main()
