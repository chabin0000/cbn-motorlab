"""Run a supervised, randomized duty sweep using the Pico bench client."""

import csv
import random
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from serial import Serial

from bench import collect


def stationary(connection, voltage=8):
    connection.reset_input_buffer()
    start = None
    count = None
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        line = connection.readline()
        if not line.startswith(b"DATA,"):
            continue
        _, ms, duty, position, volts, amps = line.decode("ascii").strip().split(",")
        if not volts or not amps:
            # After a long pulse read, wait for a fresh INA219 conversion.
            count = None
            continue
        if int(duty) or not voltage - 0.35 <= float(volts) <= voltage + 0.15 or not -0.2 <= float(amps) <= 1.2:
            raise RuntimeError("대기 중 출력 또는 전원 이상")
        if count != position:
            count = position
            start = int(ms)
        if int(ms) - start >= 500:
            return int(count)
    raise RuntimeError("정지 또는 센서 응답 확인 실패")


def main():
    output = Path(__file__).parent / datetime.now().strftime("A-8V-%Y%m%d-%H%M%S")
    output.mkdir()
    print(output, flush=True)
    rng = random.Random(2512)
    plan = [(block, duty) for block in range(1, 6)
            for duty in rng.sample(range(0, 101, 20), 6)]
    with (output / "runs.csv").open("x", encoding="utf-8-sig", newline="") as log:
        runs = csv.writer(log)
        runs.writerow(["trial", "block", "duty_pct", "file", "start_local", "initial_count",
                       "stopped_count", "status"])
        with Serial("COM6", timeout=0.04, write_timeout=0.1) as connection:
            for trial, (block, duty) in enumerate(plan, 1):
                name = f"block{block:02d}-duty{duty:03d}.csv"
                args = SimpleNamespace(mode="run", duty=duty, voltage=8, seconds=6,
                                       counts_per_rev=1328.45, output=output / name)
                initial = stationary(connection)
                print(f"START {trial}/30  {duty}%", flush=True)
                started = datetime.now().isoformat(timespec="seconds")
                with args.output.open("x", encoding="utf-8-sig", newline="") as record:
                    writer = csv.writer(record)
                    writer.writerow(["time_ms", "duty_pct", "quadrature_count", "counts_per_rev",
                                     "rpm_signed", "driver_voltage_V", "supply_current_A", "input_power_W"])
                    try:
                        collect(args, connection, writer)
                    finally:
                        connection.write(b"STOP\n")
                stopped = stationary(connection)
                runs.writerow([trial, block, duty, name, started, initial, stopped, "DONE"])
                log.flush()
                print(f"DONE {trial}/30   delta={stopped - initial}", flush=True)
                if trial < len(plan):
                    time.sleep(5)


if __name__ == "__main__":
    main()
