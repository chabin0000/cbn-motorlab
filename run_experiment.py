"""Run the existing MSL motor example with OpenModelica; analyze exported solver data."""

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "results"
DUTIES = (0, 20, 40, 60, 80, 100)
STEPS_US = (50, 25, 12.5)
MAIN_US = 25
STOP = 4.0
VDC, CARRIER_HZ, TOL = 100, 1000, 1e-8
WREF = 1425 * np.pi / 30
K = 95 / WREF
R, LA, LD, J, FAN, FRICTION_W = 0.05, 0.0015, 0.0045, 0.15, 50, 100
TRACE_STEP = 0.00025
WAVE_A, WAVE_B = 0.010, 0.013
WIN = 0.2
FIELDS = ("time", "fan_torque_Nm", "i_arm_A", "motor_torque_Nm",
          "omega_rad_s", "pwm_on", "v_arm_V", "v_bridge_V")
EXAMPLE = "Modelica.Electrical.PowerConverters.Examples.DCDC.HBridge.HBridge_DC_Drive"
SOURCE = "https://github.com/modelica/ModelicaStandardLibrary/tree/v4.1.0"
MSL_SHA = "39b0b3bbb8fc5f2ef3e436a4a0d635d764b890bf968e64ff4e15e558515fc430"
COLORS = ("#596575", "#386fb1", "#008377", "#9363a9", "#c26329", "#ac364b")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def csv_write(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def csv_read(path):
    with path.open(newline="", encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


def run(command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def cumulative(time, values):
    return np.r_[0, np.cumsum(np.diff(time) * (values[1:] + values[:-1]) / 2)]


def integral_at(time, values, points):
    """Exact antiderivative of the linear interpolation of native solver rows."""
    points = np.asarray(points)
    idx = np.searchsorted(time, points, side="right") - 1
    idx = np.clip(idx, 0, len(time) - 2)
    y_at = np.interp(points, time, values)
    return cumulative(time, values)[idx] + (points - time[idx]) * (values[idx] + y_at) / 2


def mean_between(time, values, a, b):
    return float(np.diff(integral_at(time, values, [a, b]))[0] / (b - a))


def extract(run_csv, duty, step_us, log):
    with run_csv.open(encoding="utf-8") as file:
        names = tuple(next(csv.reader([file.readline()])))
        require(set(names) == set(FIELDS), f"Unexpected native CSV columns: {names}")
        data = np.loadtxt(file, delimiter=",", ndmin=2)
    t, fan, i, motor, w, gate, va, v = (data[:, names.index(name)] for name in FIELDS)
    rpm = w * 30 / np.pi
    require(np.all(np.isfinite(data)) and np.all(np.diff(t) >= 0), "Invalid native CSV values")
    require(t[0] == 0 and abs(t[-1] - STOP) < 1e-10, "Incomplete simulation")
    require(np.max(np.diff(t)) <= step_us * 1e-6 + 1e-10, "Incorrect output step")
    require(i[0] == w[0] == 0 and np.all(np.isin(gate, (0, 1))), "Incorrect initial state or gate")

    # Explicit steady-state checks: two adjacent mean windows and cycle-mean drift.
    cycle_edges = np.arange(round(STOP * CARRIER_HZ) + 1) / CARRIER_HZ
    cycle_rpm = np.diff(integral_at(t, rpm, cycle_edges)) * CARRIER_HZ
    prior = mean_between(t, rpm, STOP - 2 * WIN, STOP - WIN)
    steady = mean_between(t, rpm, STOP - WIN, STOP)
    drift = abs(steady - prior)
    span = float(np.ptp(cycle_rpm[-round(WIN * CARRIER_HZ):]))
    limit = max(0.02, 0.0001 * abs(steady))
    reached = drift <= limit and span <= limit
    if duty == 0:
        require(np.max(np.abs(rpm)) < 1e-8 and np.max(np.abs(i)) < 1e-8, "0% control is not at rest")
    last_period = (t >= STOP - 1 / CARRIER_HZ - 1e-12) & (t <= STOP + 1e-12)
    outside_2pct = np.flatnonzero(np.abs(cycle_rpm - steady) > 0.02 * abs(steady))
    settle = (outside_2pct[-1] + 1) / CARRIER_HZ if len(outside_2pct) else 0.0
    peak_idx = np.argmax(rpm)
    summary = dict(duty_percent=duty, steady_rpm=steady if reached else "",
                   previous_window_rpm=prior, last_window_mean_rpm=steady,
                   window_drift_rpm=drift, last_window_cycle_mean_span_rpm=span,
                   steady_threshold_rpm=limit, steady_verified=reached,
                   last_carrier_cycle_ripple_pp_rpm=float(np.ptp(rpm[last_period])),
                   peak_rpm=float(rpm[peak_idx]), peak_time_s=float(t[peak_idx]),
                   settle_2pct_s=settle if reached and duty > 0 else "")

    # Validate the actual gate duty, pulse spacing and measured bridge voltage.
    wave = (t >= WAVE_A - 1e-12) & (t <= WAVE_B + 1e-12)
    duty_real = 100 * mean_between(t, gate, WAVE_A, WAVE_B)
    v_avg = mean_between(t, v, WAVE_A, WAVE_B)
    rising = t[1:][(np.diff(gate) > 0) & (t[1:] > WAVE_A + 1e-9) & (t[1:] < WAVE_B - 1e-9)]
    pulse_hz = 1 / float(np.median(np.diff(rising))) if 0 < duty < 100 and len(rising) >= 2 else None
    wrong_voltage = (np.abs(v - VDC * gate) >= 0.02).astype(float)
    wrong_fraction = mean_between(t, wrong_voltage, WAVE_A, WAVE_B)
    pwm_ok = (abs(duty_real - duty) < 0.02 and abs(v_avg - VDC * duty / 100) < 0.02
              and wrong_fraction < 1e-6
              and (duty in (0, 100) or (pulse_hz is not None
                   and np.max(np.abs(np.diff(rising) - 0.5 / CARRIER_HZ)) < 1e-8)))

    # Check the published equations in integral form, avoiding numerical derivatives at switches.
    # The signed friction torque uses the MSL regularized near-zero branch.
    x = w / WREF
    friction = -(FRICTION_W / WREF) * np.where(np.abs(x) > 0.001, x * np.abs(x), 0.001 * x)
    fan_error = float(np.max(np.abs(fan + FAN * x * np.abs(x))))
    torque_error = float(np.max(np.abs(motor - K * i)))
    arm_rhs = v - R * i - K * w
    rotor_rhs = motor + fan + friction
    electrical, armature, mechanical = [], [], []
    for a, b in ((0, 0.01), (0.01, 0.02), (0.10, 0.15), (3.8, 4.0)):
        di = np.diff(np.interp([a, b], t, i))[0]
        dw = np.diff(np.interp([a, b], t, w))[0]
        electrical.append(abs(mean_between(t, arm_rhs, a, b) - (LA + LD) * di / (b - a)))
        armature.append(abs(mean_between(t, va - R * i - K * w, a, b) - LA * di / (b - a)))
        mechanical.append(abs(mean_between(t, rotor_rhs, a, b) - J * dw / (b - a)))
    physics_ok = (max(electrical + armature) < 0.01 and max(mechanical) < 0.01
                  and max(torque_error, fan_error) < 1e-8)

    def count(label):
        match = re.search(rf"(\d+) {re.escape(label)}", log)
        require(match, f"Missing DASSL statistic: {label}")
        return int(match.group(1))

    with run_csv.open("rb") as file:
        raw_sha = hashlib.file_digest(file, "sha256").hexdigest()
    checks = dict(duty_percent=duty, max_solver_step_us=step_us, output_step_us=step_us,
                  native_csv_rows=len(t), pwm_duty_measured_percent=duty_real,
                  bridge_mean_v_first_3ms=v_avg, voltage_gate_mismatch_fraction=wrong_fraction,
                  pulse_hz=pulse_hz if pulse_hz is not None else "", pwm_verified=pwm_ok,
                  steady_verified=reached, last_window_mean_rpm=steady,
                  max_bridge_balance_residual_V=float(max(electrical)),
                  max_armature_balance_residual_V=float(max(armature)),
                  max_mechanical_balance_residual_Nm=float(max(mechanical)),
                  max_torque_law_error_Nm=torque_error, max_fan_law_error_Nm=fan_error,
                  physics_verified=physics_ok, dassl_steps=count("steps taken"),
                  dassl_error_test_failures=count("error test failures"),
                  dassl_convergence_failures=count("convergence test failures"),
                  raw_native_csv_sha256=raw_sha)

    # The shared 0.25-ms grid contains real solver output for all three step sizes.
    targets = np.arange(round(STOP / TRACE_STEP) + 1) * TRACE_STEP
    hi = np.clip(np.searchsorted(t, targets - 1e-10, side="left"), 0, len(t) - 1)
    require(np.max(np.abs(t[hi] - targets)) < 1e-9, "A requested native sample is absent")
    trace = np.column_stack((t[hi], rpm[hi], w[hi], i[hi], motor[hi], fan[hi]))
    waves = np.column_stack((np.clip(t[wave] - WAVE_A, 0, WAVE_B - WAVE_A) * 1000,
                             t[wave], gate[wave], v[wave], va[wave]))
    # Keep the native samples needed to reproduce both steady-state means.
    final = (t >= STOP - 2 * WIN - 1e-12) & (t <= STOP + 1e-12)
    final_samples = np.column_stack((t[final], rpm[final])) if step_us == MAIN_US else None
    return summary, checks, trace, waves, final_samples


def run_all(args):
    prefix = ["wsl.exe", "-d", args.distro, "--exec"] if os.name == "nt" else []

    def command(*items, **kwargs):
        return run(prefix + list(items), **kwargs)

    def capture(*items):
        return command(*items, stdout=subprocess.PIPE).stdout.decode("utf-8").strip()

    version = capture("omc", "--version")
    msl = args.msl or f"{capture('printenv', 'HOME')}/.local/share/pwm-modelica/ModelicaStandardLibrary-4.1.0"
    for msl_file in ("Complex.mo", "ModelicaServices/package.mo", "Modelica/package.mo"):
        command("test", "-r", f"{msl}/{msl_file}")
    build_dir = capture("mktemp", "-d", "/tmp/pwm-study.XXXXXXXX")

    def write(name, payload):
        command("tee", f"{build_dir}/{name}", input=payload, stdout=subprocess.DEVNULL)

    def in_build(script, *script_args, **kwargs):
        return command("bash", "-c", 'cd "$1"; shift; ' + script,
                       "pwm-study", build_dir, *script_args, **kwargs)

    try:
        loads = "\n".join(f"loadFile({json.dumps(f'{msl}/{item}')}, uses=false);" for item in
                          ("Complex.mo", "ModelicaServices/package.mo", "Modelica/package.mo"))
        mos = f'''setCommandLineOptions("--numProcs=2");
{loads}
loadFile("PWMExperiment.mo", uses=false);
getErrorString();
buildModel(PWMExperiment, startTime=0, stopTime={STOP}, numberOfIntervals={round(STOP / (MAIN_US * 1e-6))}, tolerance={TOL}, method="dassl", outputFormat="csv", variableFilter="{'|'.join(FIELDS)}");
getErrorString();
'''
        write("PWMExperiment.mo", (ROOT / "PWMExperiment.mo").read_bytes())
        write("build.mos", mos.encode())
        build_log = in_build("omc build.mos", stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout.decode()
        require("Error:" not in build_log and f"{build_dir}/PWMExperiment" in build_log, build_log)
        print(f"{version}: compiled the MSL example configuration", flush=True)

        def one(pair):
            duty, step = pair
            remote = f"native_{duty}_{step}.csv"
            cmd = ["./PWMExperiment", f"-override=internalDuty={(1 + duty / 100) / 2}",
                   f"-stepSize={step * 1e-6:.10g}",
                   f"-maxStepSize={step * 1e-6:.10g}", f"-r={remote}", "-lv=LOG_STATS"]
            result = in_build('"$@"', *cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            log = result.stdout.decode()
            require("simulation finished successfully" in log.lower() and "warning |" not in log.lower(), log)
            if args.keep_native:
                args.keep_native.mkdir(parents=True, exist_ok=True)
                path = args.keep_native / remote
            else:
                path = Path(local_tmp) / remote
            with path.open("wb") as dest:
                in_build('cat "$1"', remote, stdout=dest)
            record = extract(path, duty, step, log)
            print(f"{duty:>3}% | h_max={step:4g} us | {record[0]['last_window_mean_rpm']:.6f} rpm | "
                  f"PWM={record[1]['pwm_verified']}, steady={record[0]['steady_verified']}, physics={record[1]['physics_verified']}", flush=True)
            return record

        pairs = [(d, h) for h in (MAIN_US, 50, 12.5) for d in DUTIES]
        with tempfile.TemporaryDirectory(prefix="pwm-data-") as local_tmp:
            with ThreadPoolExecutor(max_workers=args.jobs) as pool:
                records = dict(zip(pairs, pool.map(one, pairs)))
        return version, records, build_log.strip()
    finally:
        # mktemp created this exact private path; never remove a caller-supplied directory.
        if re.fullmatch(r"/tmp/pwm-study\.[A-Za-z0-9]{8}", build_dir):
            command("rm", "-r", "--", build_dir)


def make_plots():
    font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "malgun.ttf"
    ko = font.is_file()
    if ko:
        font_manager.fontManager.addfont(font)
        plt.rcParams["font.family"] = "Malgun Gothic"
    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "axes.unicode_minus": False,
                         "axes.labelcolor": "#263449", "axes.titlecolor": "#152539", "font.size": 11,
                         "xtick.color": "#34445a", "ytick.color": "#34445a", "grid.color": "#dce5ee"})

    def label(korean, english):
        return korean if ko else english

    waves = csv_read(OUTPUT / "pwm_waveform_samples.csv")
    traces = csv_read(OUTPUT / "time_series.csv")
    summary = csv_read(OUTPUT / "steady_state.csv")

    fig, axes = plt.subplots(3, 2, figsize=(10, 6.8), sharex=True, sharey=True, layout="constrained")
    fig.suptitle(label("듀티비별 PWM 구동 전압", "Bridge PWM voltage at each duty cycle"), fontsize=17)
    for duty, ax, color in zip(DUTIES, axes.flat, COLORS):
        data = [r for r in waves if int(r["duty_percent"]) == duty]
        xs, ys = ([float(r[key]) for r in data] for key in ("relative_time_ms", "bridge_v"))
        line, = ax.plot(xs, ys, color=color, lw=1.55)
        require(np.array_equal(line.get_xydata(), np.column_stack((xs, ys))), "PWM plot/CSV mismatch")
        ax.set(title=f"{duty}%", xlim=(0, 3), ylim=(-9, 113), xticks=np.arange(0, 3.1, .5), yticks=[0, 100])
        ax.grid(axis="x", alpha=.85)
    fig.supxlabel(label("시간 (ms) · 시뮬레이션의 10–13 ms 구간", "Time (ms) · simulation interval 10–13 ms"))
    fig.supylabel(label("H 브리지 출력 전압 (V)", "H-bridge output voltage (V)"))
    fig.savefig(OUTPUT / "pwm_waveforms.png", dpi=180)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 5.2), layout="constrained")
    ax.set(title=label("PWM 듀티비에 따른 DC 모터의 가속과 안정화", "DC motor startup and settling by PWM duty"),
           xlabel=label("시간 (s)", "Time (s)"), ylabel=label("회전 속도 (RPM)", "Speed (RPM)"), xlim=(0, STOP))
    ax.axvspan(STOP - WIN, STOP, color="#d8e5ee", alpha=.7,
               label=label("정상상태 평균 구간", "Final averaging window"))
    for duty, color in zip(DUTIES, COLORS):
        data = [r for r in traces if int(r["duty_percent"]) == duty]
        xs, ys = ([float(r[key]) for r in data] for key in ("time_s", "rpm"))
        line, = ax.plot(xs, ys, label=f"{duty}%", lw=1.65, color=color)
        require(np.array_equal(line.get_xydata(), np.column_stack((xs, ys))), "Time plot/CSV mismatch")
    ax.grid(alpha=.85)
    ax.legend(ncol=4, loc="upper right", framealpha=.92)
    fig.savefig(OUTPUT / "speed_over_time.png", dpi=180)
    plt.close(fig)

    fig, (ax, residual) = plt.subplots(2, 1, figsize=(8.4, 7), sharex=True, layout="constrained",
                                       height_ratios=(2.4, 1))
    fig.suptitle(label("듀티비와 정상상태 회전 속도", "Duty cycle and steady speed"), fontsize=17)
    x = np.array([float(row["duty_percent"]) for row in summary])
    y = np.array([float(row["steady_rpm"]) for row in summary])
    reference = y[-1] * x / 100
    ax.plot(x, reference, "--", color="#8f9bad", lw=1.3,
            label=label("0%와 100% 기준의 정비례선", "Proportional line through 0% and 100%"))
    line, = ax.plot(x, y, "o-", color="#007e75", lw=1.75, label=label("시뮬레이션", "Simulation"))
    require(np.array_equal(line.get_xydata(), np.column_stack((x, y))), "Steady plot/CSV mismatch")
    for duty, speed in zip(x, y):
        ax.annotate(f"{speed:,.1f}", (duty, speed), xytext=(0, 7), textcoords="offset points",
                    ha="center", color="#174740", fontsize=9)
    ax.set(ylabel=label("정상상태 속도 (RPM)", "Steady speed (RPM)"), ylim=(-70, max(y) * 1.13))
    ax.legend(loc="upper left")
    residual.axhline(0, lw=1, color="#8f9bad")
    residual.plot(x, y - reference, "o-", color="#007e75", lw=1.45)
    residual.set(xlabel=label("PWM 듀티비 (%)", "PWM duty (%)"),
                 ylabel=label("정비례선과의 차이\n(RPM)", "Difference from line\n(RPM)"), xticks=DUTIES)
    for panel in (ax, residual):
        panel.grid(alpha=.85)
    fig.savefig(OUTPUT / "duty_vs_steady_speed.png", dpi=180)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distro", default="Ubuntu", help="WSL distro name on Windows")
    parser.add_argument("--msl", help="Linux path to unpacked ModelicaStandardLibrary-4.1.0")
    parser.add_argument("--jobs", type=int, default=4, help="parallel simulator processes")
    parser.add_argument("--keep-native", type=Path, help="optionally also save all 18 native OpenModelica CSVs")
    args = parser.parse_args()
    if args.keep_native:
        args.keep_native = args.keep_native.resolve()
    version, records, build_log = run_all(args)
    OUTPUT.mkdir(exist_ok=True)

    verify = []
    for d in DUTIES:
        primary, fine = records[d, MAIN_US], records[d, 12.5]
        for h in STEPS_US:
            _, row, trace, _, _ = records[d, h]
            delta = abs(row["last_window_mean_rpm"] - fine[1]["last_window_mean_rpm"])
            trace_diff = float(np.max(np.abs(trace[:, 1] - fine[2][:, 1])))
            row.update(steady_abs_diff_vs_12p5us_rpm=delta, trace_max_abs_diff_vs_12p5us_rpm=trace_diff,
                       convergence_verified=delta < 0.1 and trace_diff < 0.5)
            verify.append(row)
        require(primary[1]["steady_verified"], f"No steady state at {d}%; see simulation log")
    csv_write(OUTPUT / "verification.csv", verify)
    require(all(row["physics_verified"] and row["pwm_verified"] and row["steady_verified"]
                and row["convergence_verified"] and row["dassl_convergence_failures"] == 0 for row in verify),
            "A verification condition failed; inspect verification.csv before using the results")

    summary, waves, trace_data, final_data = [], [], [], []
    for d in DUTIES:
        row, checks, trace, wave, final = records[d, MAIN_US]
        summary.append(row | {"pwm_duty_measured_percent": checks["pwm_duty_measured_percent"],
                              "bridge_mean_v_first_3ms": checks["bridge_mean_v_first_3ms"]})
        waves.extend(dict(duty_percent=d, relative_time_ms=rel, time_s=t, pwm_on=int(g), bridge_v=v, armature_v=va)
                     for rel, t, g, v, va in wave)
        trace_data.extend(dict(duty_percent=d, time_s=t, rpm=n, omega_rad_s=w, armature_i_a=i,
                               motor_torque_nm=torque, fan_torque_nm=fan) for t, n, w, i, torque, fan in trace)
        final_data.extend(dict(duty_percent=d, time_s=t, rpm=n) for t, n in final)
    csv_write(OUTPUT / "steady_state.csv", summary)
    csv_write(OUTPUT / "pwm_waveform_samples.csv", waves)
    csv_write(OUTPUT / "time_series.csv", trace_data)
    csv_write(OUTPUT / "steady_window_samples.csv", final_data)

    conditions = dict(simulator=version, modelica_standard_library="4.1.0", library_source=SOURCE,
                      library_tarball_sha256=MSL_SHA, example=EXAMPLE, motor_is_catalog_model=False,
                      python=sys.version.split()[0], numpy=np.__version__, matplotlib=matplotlib.__version__,
                      duty_percent=list(DUTIES), supply_V=VDC, carrier_Hz=CARRIER_HZ,
                      bridge_pulse_Hz_in_interior_conditions=2 * CARRIER_HZ,
                      duration_s=STOP, armature_R_ohm=R, armature_L_H=LA, smoothing_L_H=LD,
                      rotor_J_kg_m2=J, stator_fixed=True, rated_rpm=1425, nominal_armature_V=100,
                      nominal_armature_A=100, reference_speed_rad_s=WREF,
                      Ke_V_per_rad_s=K, Kt_Nm_per_A=K, friction_P_at_ref_W=FRICTION_W,
                      friction_speed_exponent=2, fan_load_magnitude_at_ref_Nm=FAN,
                      scheduled_load_Nm=0, initial_current_A=0, initial_speed_rad_s=0,
                      initial_angle_rad=0, copper_temperature_K=293.15, resistance_temperature_coefficient=0,
                      brush_core_stray_losses="disabled by example defaults",
                      bridge_on_resistance_per_device_ohm=1e-5, bridge_off_conductance_per_device_S=1e-5,
                      bridge_knee_voltage_V=0, solver="DASSL with switching events", tolerance=TOL,
                      max_solver_steps_us=list(STEPS_US), native_output_steps_us=list(STEPS_US),
                      primary_solver_step_us=MAIN_US, published_trace_step_s=TRACE_STEP,
                      waveform_time_range_s=[WAVE_A, WAVE_B], steady_windows_s=[[3.6, 3.8], [3.8, 4]],
                      steady_threshold="max(0.02 rpm, 0.01% of final mean)",
                      max_allowed_convergence_error_rpm={"steady": 0.1, "shared_transient_grid": 0.5},
                      openmodelica_build_output=build_log)
    (OUTPUT / "experiment_conditions.json").write_text(json.dumps(conditions, ensure_ascii=False, indent=2) + "\n",
                                                       encoding="utf-8")
    make_plots()
    print(f"Verified all {len(verify)} solver runs and three CSV-derived figures in {OUTPUT}", flush=True)


if __name__ == "__main__":
    main()
