import time
from array import array

import board
import busio
import digitalio
import pwmio
import rotaryio
import rp2pio
import usb_cdc
from microcontroller import watchdog
from watchdog import WatchDogMode


INA219 = 0x45  # Address detected on the assembled SEN0291.
AVERAGE_16_TRIGGERED = (0xC << 7) | (0xC << 3) | 3
HEARTBEAT_MS = 500


def now_ms():
    return time.monotonic_ns() // 1_000_000


reverse = digitalio.DigitalInOut(board.GP7)
reverse.switch_to_output(value=False)
forward = pwmio.PWMOut(board.GP6, duty_cycle=0, frequency=2000, variable_frequency=True)
# PIO reads the pad input bus without changing the PWM pin mux.
# mov isr, pins / push block, two cycles per sample. GP6 is bit 30 from GP8.
scope = rp2pio.StateMachine(bytes((0xc0, 0xa0, 0x20, 0x80)), frequency=2000000,
                           first_in_pin=board.GP8, in_pin_count=1, in_shift_right=False, fifo_type="txrx")
trace = array("I", [0]) * 21000
encoder = rotaryio.IncrementalEncoder(board.GP2, board.GP3, divisor=1)
serial = usb_cdc.data
if serial is None:
    raise RuntimeError("Copy boot.py and power-cycle the Pico to enable USB data CDC")
serial.timeout = 0
serial.write_timeout = 0.02
i2c = busio.I2C(board.GP5, board.GP4, frequency=100_000)
if not i2c.try_lock():
    raise RuntimeError("INA219 bus is unavailable")
watchdog.timeout = 1.0
watchdog.mode = WatchDogMode.RESET


def read_register(address):
    response = bytearray(2)
    i2c.writeto_then_readfrom(INA219, bytes((address,)), response)
    return (response[0] << 8) | response[1]


class Meter:
    def __init__(self):
        self.pending_since = None
        self.next_read = 0
        self.sample_time = None
        self.voltage = None
        self.current = None

    def tick(self, timestamp):
        try:
            if self.pending_since is None:
                if timestamp >= self.next_read:
                    config = AVERAGE_16_TRIGGERED
                    i2c.writeto(INA219, bytes((0, config >> 8, config & 255)))
                    self.pending_since = timestamp
                return
            elapsed = timestamp - self.pending_since
            if elapsed < 18:
                return
            bus_data = read_register(2)
            if bus_data & 2:
                shunt = read_register(1)
                if shunt & 0x8000:
                    shunt -= 65536
                self.voltage = (bus_data >> 3) * 0.004
                self.current = shunt * 0.001
                self.sample_time = timestamp
                self.pending_since = None
                self.next_read = timestamp + 10
            elif elapsed >= 50:
                raise OSError("INA219 conversion timed out")
        except OSError:
            self.sample_time = None
            self.pending_since = None
            self.next_read = timestamp + 30

    def fresh(self, timestamp):
        return self.sample_time is not None and timestamp - self.sample_time <= 75


meter = Meter()
command = bytearray()
discard_line = False
duty = 0
run_until = None
heartbeat_until = 0
target_voltage = 0
start_time = now_ms()
next_report = 0
fast = False
capturing = False
trace_length = 0


def send(message):
    if not serial.connected:
        return False
    try:
        payload = (message + "\n").encode("ascii")
        return serial.write(payload) == len(payload)
    except OSError:
        return False


def stop(reason):
    global run_until, duty, fast, capturing
    forward.duty_cycle = 0
    reverse.value = False
    run_until = None
    duty = 0
    fast = False
    capturing = False
    send("STOP," + reason)


def valid_supply(timestamp, target):
    return (meter.fresh(timestamp)
            and target - 0.35 <= meter.voltage <= target + 0.15
            and -0.20 <= meter.current <= 1.30)


def report(timestamp, sampled_duty):
    volts = "{:.3f}".format(meter.voltage) if meter.fresh(timestamp) else ""
    amps = "{:.3f}".format(meter.current) if meter.fresh(timestamp) else ""
    if fast:
        meter_ms = meter.sample_time - start_time if meter.fresh(timestamp) else ""
        return send("SAMPLE,{},{},{},{},{},{}".format(
            timestamp - start_time, sampled_duty, encoder.position, volts, amps, meter_ms))
    return send("DATA,{},{},{},{},{}".format(
        timestamp - start_time, sampled_duty, encoder.position, volts, amps))


def capture_wave(hz):
    global capturing, trace_length
    capturing = False
    trace_length = min(len(trace), 10500000 // hz)
    scope.clear_rxfifo()
    scope.readinto(trace, end=trace_length)


def send_wave():
    last = trace[0] & (1 << 30)
    start = None
    widths = []
    for i in range(1, trace_length):
        level = trace[i] & (1 << 30)
        if level == last:
            continue
        if start is not None:
            widths.append(round((i - start) * 2000000 / scope.frequency))
            if len(widths) == 16:
                break
            start = i
        elif level:
            start = i
        last = level
    return send("WAVE," + ",".join(str(width) for width in widths))


def handle(line, timestamp):
    global duty, run_until, heartbeat_until, target_voltage, fast, next_report, capturing, trace_length
    if line == b"STOP":
        stop("USER")
    elif line == b"PING" and run_until is not None:
        heartbeat_until = timestamp + HEARTBEAT_MS
    elif line == b"SELFTEST" and run_until is None:
        if not meter.fresh(timestamp) or meter.voltage > 0.1:
            send("REJECT,DISCONNECT_DC")
            return
        try:
            forward.frequency = 2000
            forward.duty_cycle = 39321
            capture_wave(2000)
        finally:
            forward.duty_cycle = 0
        send_wave()
        send("STOP,TEST")
    elif line.startswith(b"DOWN ") and run_until is not None:
        # Only decrease a live 8 V threshold trial. Never extend the run or heartbeat.
        value = line[5:]
        if (target_voltage != 8 or duty > 20 or not value.isdigit()
                or int(value) >= duty or timestamp >= run_until or timestamp >= heartbeat_until
                or not valid_supply(timestamp, target_voltage)):
            stop("BAD_STEP")
            return
        duty = int(value)
        forward.duty_cycle = round(duty * 65535 / 100)
        if not send("STEP,{},{},{}".format(timestamp - start_time, duty, encoder.position)):
            stop("TX_FAILED")
    elif line.startswith(b"MEASURE ") and run_until is None:
        try:
            requested, millivolts, hz, capture = map(int, line.split()[1:])
        except ValueError:
            send("REJECT,ARGS")
            return
        if (requested not in (60, 100) or millivolts not in (5000, 6500, 8000)
                or hz not in (500, 1000, 2000, 4000, 8000) or capture not in (0, 1)
                or (requested == 100 and (hz != 2000 or millivolts != 8000 or capture))
                or (millivolts != 8000 and hz != 2000)):
            send("REJECT,LIMIT")
            return
        if not valid_supply(timestamp, millivolts / 1000):
            send("REJECT,CHECK_VM_SENSOR")
            return
        forward.frequency = hz
        trace_length = 0
        capturing = bool(capture)
        timestamp = now_ms()
        if send("START,{},{},{}".format(timestamp - start_time, requested, encoder.position)):
            fast = True
            target_voltage = millivolts / 1000
            duty = requested
            heartbeat_until = timestamp + HEARTBEAT_MS
            run_until = timestamp + 6000
            next_report = timestamp + 20
            forward.duty_cycle = round(duty * 65535 / 100)
        else:
            stop("TX_FAILED")
    elif line.startswith(b"RUN ") and run_until is None:
        try:
            requested, volts, duration = map(int, line.split()[1:])
        except ValueError:
            send("REJECT,ARGS")
            return
        max_duration = 120000 if (volts, requested) == (5, 100) else 6000
        if not (0 <= requested <= 100 and volts in (5, 8) and 200 <= duration <= max_duration):
            send("REJECT,LIMIT")
        elif not valid_supply(timestamp, volts):
            send("REJECT,CHECK_VM_SENSOR")
        elif send("START,{},{}".format(timestamp - start_time, requested)):
            forward.frequency = 2000
            duty = requested
            target_voltage = volts
            heartbeat_until = timestamp + HEARTBEAT_MS
            run_until = timestamp + duration
            forward.duty_cycle = round(requested * 65535 / 100)


try:
    while True:
        watchdog.feed()
        timestamp = now_ms()
        if run_until is not None:
            if not serial.connected or timestamp >= heartbeat_until:
                stop("HOST_LOST")
            elif timestamp >= run_until:
                forward.duty_cycle = 0
                ended = report(timestamp, duty)
                if fast and trace_length:
                    ended = send_wave() and ended
                stop("DONE" if ended else "TX_FAILED")
            elif not valid_supply(timestamp, target_voltage):
                stop("SUPPLY_OR_SENSOR")
        if not serial.connected:
            if command:
                command = bytearray()
            discard_line = False
        elif serial.in_waiting:
            for byte in serial.read(min(serial.in_waiting, 32)) or b"":
                if byte == 10:
                    if not discard_line:
                        handle(bytes(command).strip(), now_ms())
                    command = bytearray()
                    discard_line = False
                elif discard_line:
                    continue
                elif len(command) < 48:
                    command.append(byte)
                else:
                    command = bytearray()
                    discard_line = True
                    stop("BAD_COMMAND")
        meter.tick(now_ms())
        if capturing and timestamp >= run_until - 5000:
            capture_wave(forward.frequency)
        timestamp = now_ms()
        if timestamp >= next_report:
            next_report = timestamp + (20 if fast else 100)
            sent = report(timestamp, duty)
            if not sent and run_until is not None:
                stop("TX_FAILED")
        time.sleep(0.002)
finally:
    forward.duty_cycle = 0
    reverse.value = False
