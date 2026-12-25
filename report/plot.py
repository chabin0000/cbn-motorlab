"""Recompute the report's figures from the recorded counts, pulse widths and model data."""
from pathlib import Path
import csv
import json
import os
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LAB = ROOT / "CBN MotorLab" / "실물 조립"
A = ("A-8V-20261225-171447", "A-8V-20261225-175006")
B = ("B-8V-20261225-172402", "B-8V-20261225-175605")
CDE = ("CDE", "CDE-2")
N = 1328.45
BLUE = "#006581"
ORANGE = "#b7461c"
INK = "#173445"
GRAY = "#667784"


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def check(value, expected, tol=0.0006):
    if abs(float(value) - float(expected)) > tol:
        raise ValueError(f"Data mismatch: {value} != {expected}")


def steady(t, counts):
    edge = np.arange(5000, 6001, 100)
    speeds = -np.diff(np.interp(edge, t, counts)) * 600 / N
    avg = speeds.mean()
    stable = (abs(speeds[:5].mean() - speeds[5:].mean()) <= max(2, avg * 0.01)
              and np.ptp(speeds) <= max(4, avg * 0.03))
    return avg, bool(stable)


def integrate(t, values):
    times = np.r_[5000, t[(t > 5000) & (t < 6000)], 6000]
    return np.trapezoid(np.interp(times, t, values), times / 1000)


def motion(samples):
    # Require strictly forward travel over the entire qualifying interval.
    start = samples[0]
    for old, new in zip(samples, samples[1:]):
        if new[1] >= old[1]:
            start = new
        elif new[0] - start[0] >= 250 and start[1] - new[1] >= N / 4:
            return True
    return False


def thresholds(folder):
    raw = read(folder / "samples.csv")
    results = read(folder / "thresholds.csv")
    assert len(results) == 5
    out = []
    for row in results:
        groups = {}
        for line in raw:
            if line["repeat"] != row["repeat"]:
                continue
            key = line["test"], int(line["duty_pct"])
            groups.setdefault(key, []).append((int(line["ms"]), int(line["count"])))
        start = min(d for (test, d), samples in groups.items() if test == "up" and motion(samples))
        stop = min(d for test, d in groups if test == "down")
        assert start == int(row["start_pct"]) and stop == int(row["stop_pct"])
        last = groups["down", stop]
        unchanged = 0
        for time, count in reversed(last):
            if count != last[-1][1]:
                break
            unchanged = last[-1][0] - time
        assert unchanged >= 500 and motion(groups["down", 12])
        out.append([start, stop, int(motion(groups["up", 12]))])
    return out


def collect():
    all_speeds = {}
    stability = []
    transients = {60: [], 100: []}
    thresholds_all = []
    for session in range(2):
        folder = LAB / A[session]
        trials = {r["trial"]: r for r in read(folder / "trials.csv")}
        runs = read(folder / "runs.csv")
        assert len(runs) == len(trials) == 30
        for run in runs:
            trial = trials[run["trial"]]
            rows = read(folder / run["file"])
            t = np.array([int(r["time_ms"]) for r in rows])
            counts = np.array([int(r["quadrature_count"]) for r in rows])
            assert t[-1] >= 6000 and np.all(np.diff(t) > 0)
            assert all(float(r["counts_per_rev"]) == N for r in rows)
            rpm, stable = steady(t, counts)
            check(rpm, trial["rpm"])
            check(integrate(t, [float(r["input_power_W"]) for r in rows]), trial["power_W"], 0.000006)
            assert stable == (trial["stable"] == "True")
            stability.append(stable)
            all_speeds.setdefault(("A", int(run["duty_pct"])), []).append(rpm)
        thresholds_all.extend(thresholds(LAB / B[session]))
        folder = LAB / CDE[session]
        runs = [row for file in sorted(folder.glob("runs-*.csv")) for row in read(file)]
        trials = {r["file"]: r for r in read(folder / "trials.csv")}
        assert len(runs) == len(trials) == 40
        for run in runs:
            trial = trials[run["file"]]
            rows = read(folder / run["file"])
            t = np.array([int(r["ms"]) for r in rows])
            counts = np.array([int(r["count"]) for r in rows])
            assert t[0] == 0 and t[-1] >= 6000 and np.all(np.diff(t) > 0)
            rpm, stable = steady(t, counts)
            check(rpm, trial["rpm"])
            assert stable == (trial["stable"] == "True")
            stability.append(stable)
            meter = {int(r["meter_ms"]): r for r in rows[1:]}
            times = np.array(sorted(meter))
            for column, field in [("V", "voltage"), ("W", "power"), ("A", "current")]:
                check(integrate(times, [float(meter[x][column]) for x in times]), trial[field], 0.00000051)
            v, f, d = float(run["voltage_set"]), int(run["hz_set"]), int(run["duty_set"])
            all_speeds.setdefault(("CDE", v, f, d), []).append(rpm)
            if d == 60:
                pulse = np.array([int(p) for p in run["pulse_us"].split()][2:])
                assert len(pulse) == 14
                check(7e6 / pulse.sum(), trial["measured_hz"], 0.0051)
                check(100 * pulse[::2].sum() / pulse.sum(), trial["measured_duty_pct"])
            if v == 8 and f == 2000:
                speed = -np.diff(np.interp(np.arange(0, 6001, 20), t, counts)) * 3000 / N
                transients[d].append(speed / rpm * 100)
    assert len(stability) == 140
    comparison = read(LAB / CDE[1] / "comparison.csv")
    assert len(comparison) == 14
    for row in comparison:
        duty = int(row["duty_pct"])
        key = ("A", duty) if row["test"] == "A" else ("CDE", float(row["voltage_set"]), int(row["hz_set"]), duty)
        data = all_speeds[key]
        assert len(data) == 10
        for name, values in [("first_rpm", data[:5]), ("second_rpm", data[5:]), ("mean_rpm", data)]:
            check(np.mean(values), row[name])
        check(statistics.stdev(data), row["sd_rpm"])
    print("Completed runs:", len(stability), "Stable:", sum(stability), "Start/stop pairs:", len(thresholds_all))
    return comparison, np.array(thresholds_all), transients


def plot():
    comparison, limits, transients = collect()
    duty = [r for r in comparison if r["test"] == "A"]
    data = [r for r in comparison if r["test"] == "CDE"]
    voltage = [r for r in data if r["hz_set"] == "2000" and r["duty_pct"] == "60"]
    freq = [r for r in data if r["voltage_set"] == "8.0" and r["duty_pct"] == "60"]
    model = read(ROOT / "results/steady_state.csv")
    verify = read(ROOT / "results/verification.csv")
    assert len(verify) == 18 and all(r["convergence_verified"] == "True" and r["steady_verified"] == "True" for r in verify)
    model_rpm = np.array([float(r["steady_rpm"]) for r in model])
    model_rpm[0] = 0
    curves = read(ROOT / "results/time_series.csv")
    dt = np.arange(10, 801, 20)
    transient = {}
    for d in [60, 100]:
        raw = np.array([float(r["rpm"]) for r in curves if int(r["duty_percent"]) == d])
        raw = ((raw[1:] + raw[:-1]) / 2).reshape(-1, 80).mean(axis=1)
        transient[d] = raw / raw[-50:].mean() * 100
    rpm = np.array([float(r["mean_rpm"]) for r in duty])
    normalized = rpm * 100 / rpm[-1]
    sim = model_rpm * 100 / model_rpm[-1]
    print("Mean absolute difference (pp):", np.abs(normalized - sim).mean())
    print("Thresholds:", limits.mean(axis=0))
    print("Mean input power reduction:", 100 * (1 - float(freq[-1]["mean_watts"]) / float(freq[0]["mean_watts"])))
    font = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / "malgun.ttf"
    if font.is_file():
        font_manager.fontManager.addfont(font)
        plt.rcParams["font.family"] = "Malgun Gothic"
    else:
        plt.rcParams["font.family"] = ["Noto Sans CJK KR", "NanumGothic", "DejaVu Sans"]
    plt.rcParams.update({"axes.unicode_minus": False, "font.size": 10, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.labelcolor": INK, "text.color": INK,
                         "xtick.color": INK, "ytick.color": INK, "axes.edgecolor": "#b6c6ce",
                         "legend.frameon": False, "lines.linewidth": 1.9, "lines.markersize": 5})
    def panels(height=2.55, count=2):
        fig, axes = plt.subplots(1, count, figsize=(7.2, height), layout="constrained")
        for ax in np.atleast_1d(axes):
            ax.grid(axis="y", color="#e1e7ec", lw=0.8)
            ax.set_axisbelow(True)
            ax.tick_params(axis="both", length=3, labelsize=9)
        return fig, axes

    def save(fig, name):
        fig.savefig(HERE / (name + ".png"), dpi=280, facecolor="white")
        plt.close(fig)

    fig, (a, b) = panels(2.68)
    x = [int(r["duty_pct"]) for r in duty]
    for r, style, color, label in [("first_rpm", "o-", BLUE, "1차"), ("second_rpm", "s--", ORANGE, "2차")]:
        a.plot(x, [float(k[r]) for k in duty], style, color=color, label=label)
    a.set(xticks=x, xlabel="듀티비 (%)", ylabel="평균 속도 (RPM)", ylim=(-110, 4400))
    a.legend(loc="upper left", fontsize=9)
    b.plot(x, normalized, "o-", color=BLUE, label="실측 10회")
    b.plot(x, sim, "s--", color=ORANGE, label="가상 실험")
    b.set(xticks=x, xlabel="듀티비 (%)", ylabel="상대 속도 (%)", ylim=(-4, 108))
    b.legend(loc="upper left", fontsize=9)
    save(fig, "duty")

    fig, a = panels(2.65, 1)
    idx = np.arange(1, 11)
    a.vlines(idx, limits[:, 1], limits[:, 0], color="#bfd0da", linewidth=2.2)
    a.plot(idx, limits[:, 0], "o", color=BLUE, label="정지 상태에서 기동", ms=6.5)
    a.plot(idx, limits[:, 1], "s", color=ORANGE, label="회전 중 감속하여 정지", ms=6.5)
    a.axvline(5.5, color=GRAY, ls=":", lw=1)
    a.set(xticks=idx, yticks=np.arange(10, 15), ylim=(9.4, 15.5), ylabel="듀티비 (%)", xlabel="반복 번호")
    a.legend(loc="upper center", ncol=2, fontsize=9)
    save(fig, "thresholds")

    fig, (a, b) = panels(2.47)
    for key, style, color, label in [("first", "o-", BLUE, "1차"), ("second", "s--", ORANGE, "2차")]:
        a.plot([float(r[key+"_volts"]) for r in voltage], [float(r[key+"_rpm"]) for r in voltage],
               style, color=color, label=label)
        b.plot([float(r["measured_hz"]) for r in freq], [float(r[key+"_watts"]) for r in freq],
               style, color=color, label=label)
    a.set(xlabel="드라이버 입력 전압 (V)", ylabel="평균 속도 (RPM)", xticks=[5, 6, 7, 8], ylim=(1150, 2500))
    a.legend(loc="upper left", fontsize=9)
    b.set_xscale("log", base=2)
    b.set_xticks([float(r["measured_hz"]) for r in freq], ["500", "984", "2k", "4k", "8k"])
    b.set(xlabel="실측 주파수 (Hz)", ylabel="입력 전력 (W)", ylim=(0.54, 1.13))
    b.legend(loc="upper right", fontsize=9)
    save(fig, "supply")

    fig, axes = panels(2.73)
    for a, d in zip(axes, (60, 100)):
        samples = np.array(transients[d])[:, :len(dt)]
        mean = samples.mean(axis=0)
        sd = samples.std(axis=0, ddof=1)
        a.fill_between(dt, mean - sd, mean + sd, color=BLUE, alpha=0.17, lw=0)
        a.plot(dt, mean, color=BLUE, label="실측 10회")
        a.plot(dt, transient[d][:len(dt)], "--", color=ORANGE, label="가상 실험")
        a.set(xlabel="구동 후 시간 (ms)", ylabel="상대 속도 (%)", ylim=(0, 160), xlim=(0, 800))
        a.set_title(f"0% → {d}%", loc="left", fontsize=11, weight="bold")
        a.legend(loc="lower right", fontsize=9)
    save(fig, "transient")
    stats = {"duty": duty, "voltage": voltage, "frequency": freq, "model": model_rpm.tolist(),
             "thresholds": limits.tolist(), "comparison": comparison}
    (HERE / "report_data.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    plot()