"""Pico USB data CDC client for a supervised, single-direction bench trial."""

import argparse
import csv
import math
import time
from contextlib import nullcontext
from pathlib import Path

from serial import Serial, SerialException
from serial.tools.list_ports import comports


def collect(args, connection, destination):
    # A buffered serial line can span more than one read timeout.
    buffer = bytearray()
    running = args.mode == "run"
    started = None
    previous = None
    last_ping = 0.0
    last_display = 0.0
    deadline = time.monotonic() + args.seconds + (4 if running else 0)
    if running:
        connection.reset_input_buffer()
        connection.write(f"RUN {args.duty} {args.voltage} {round(args.seconds * 1000)}\n".encode("ascii"))

    while time.monotonic() < deadline:
        timestamp = time.monotonic()
        if running and timestamp - last_ping >= 0.10:
            connection.write(b"PING\n")
            last_ping = timestamp
        buffer.extend(connection.read(min(max(connection.in_waiting, 1), 256)))
        while b"\n" in buffer:
            line, _, remainder = buffer.partition(b"\n")
            buffer[:] = remainder
            fields = line.decode("ascii").strip().split(",")
            if fields[0] == "REJECT" and running:
                raise RuntimeError(f"구동 거부 ({fields[1]})")
            if fields[0] == "START" and running:
                started = int(fields[1])
                print("구동 시작", flush=True)
            elif fields[0] == "STOP" and running:
                if fields[1] == "DONE" and started is not None:
                    print(f"시행 완료 · {args.output}")
                    return
                raise RuntimeError(f"Pico 정지 ({fields[1]})")
            elif fields[0] == "DATA" and len(fields) == 6:
                _, elapsed, duty, count, volts, amps = fields
                elapsed, count = int(elapsed), int(count)
                if running and started is not None:
                    rpm = ""
                    if previous is not None and elapsed > previous[0]:
                        rpm = round(60000 * (count - previous[1]) /
                                    (args.counts_per_rev * (elapsed - previous[0])), 3)
                    watts = round(float(volts) * float(amps), 5) if volts and amps else ""
                    destination.writerow((elapsed - started, duty, count, args.counts_per_rev,
                                          rpm, volts, amps, watts))
                    previous = elapsed, count
                if timestamp - last_display >= 0.50:
                    print(f"count {count:>8}   VM {volts or '---':>5} V   I {amps or '---':>6} A", flush=True)
                    last_display = timestamp
        if len(buffer) > 256:
            raise RuntimeError("Pico 응답 형식을 확인하세요")

    if running or not last_display:
        raise RuntimeError("Pico 응답 시간 초과. 데이터 COM 포트와 펌웨어를 확인하세요")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("ports")
    probe = modes.add_parser("probe")
    probe.add_argument("port")
    probe.add_argument("--seconds", type=float, default=30)
    run = modes.add_parser("run")
    run.add_argument("port")
    run.add_argument("--duty", type=int, choices=range(101), required=True, metavar="0..100")
    run.add_argument("--voltage", type=int, choices=[5, 8], required=True)
    run.add_argument("--seconds", type=float, required=True)
    run.add_argument("--counts-per-rev", type=float, required=True)
    run.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if args.mode == "ports":
        for port in comports():
            print(f"{port.device:<8} {port.description}")
        return

    if not math.isfinite(args.seconds) or args.seconds <= 0:
        parser.error("--seconds must be positive and finite")
    if args.mode == "run":
        max_seconds = 120 if (args.voltage, args.duty) == (5, 100) else 6
        if not (0.2 <= args.seconds <= max_seconds and 1 <= args.counts_per_rev < math.inf):
            parser.error(f"Run duration must be 0.2–{max_seconds} s and counts/rev must be positive and finite")

    try:
        output = args.output.open("x", encoding="utf-8-sig", newline="") if args.mode == "run" else nullcontext(None)
        with output as stream, Serial(args.port, timeout=0.04, write_timeout=0.1) as connection:
            writer = csv.writer(stream) if stream is not None else None
            if writer is not None:
                writer.writerow(("time_ms", "duty_pct", "quadrature_count", "counts_per_rev",
                                 "rpm_signed", "driver_voltage_V", "supply_current_A", "input_power_W"))
            try:
                collect(args, connection, writer)
            finally:
                if args.mode == "run":
                    try:
                        connection.write(b"STOP\n")
                    except SerialException:
                        pass  # Pico also stops on disconnect or missing heartbeats.
    except KeyboardInterrupt:
        if args.mode == "run":
            raise SystemExit("사용자 중단. 물리 차단 후 기록을 확인하세요") from None
    except (OSError, RuntimeError, ValueError) as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
