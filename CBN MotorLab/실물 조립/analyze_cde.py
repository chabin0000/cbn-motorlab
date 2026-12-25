"""Analyze the voltage, PWM frequency and transient runs from measure_cde.py."""

import argparse
import csv
from pathlib import Path

import numpy as np

from measure_cde import CPR

HERE = Path(__file__).resolve().parent
FOLDER = HERE / "CDE"
MODEL = HERE.parents[1] / "results"


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def transient(edges, speed, final):
    """The same 20 ms windows and midpoint times are used for both systems."""
    centers = (edges[:-1] + edges[1:]) / 2
    def crossing(level):
        reached = np.flatnonzero(speed >= final * level)
        if not reached.size:
            return None
        i = reached[0]
        if i == 0:
            return np.interp(final * level, [0, speed[0]], [0, centers[0]])
        return np.interp(final * level, speed[i-1:i+1], centers[i-1:i+1])

    t10, t90 = crossing(0.1), crossing(0.9)
    rise = round(float(t90 - t10), 2) if t10 is not None and t90 is not None else None
    outside = np.flatnonzero(np.abs(speed - final) > max(2, 0.02 * final))
    stable_at = edges[outside[-1] + 1] if outside.size else 0
    return rise, int(stable_at) if edges[-1] - stable_at >= 1000 else None


def model_curves():
    data = read_csv(MODEL / "time_series.csv")
    curves = {}
    edges = np.arange(0, 4001, 20)
    for duty in (60, 100):
        values = np.array([float(row["rpm"]) for row in data if int(row["duty_percent"]) == duty])
        # Average each interval with the same 20 ms window as the encoder.
        speed = ((values[1:] + values[:-1]) / 2).reshape(-1, 80).mean(axis=1)
        final = speed[-50:].mean()
        curves[duty] = (speed / final, *transient(edges, speed, final))
    return curves


def reduce_run(run):
    rows = read_csv(FOLDER / run["file"])
    times = np.array([int(row["ms"]) for row in rows])
    counts = np.array([int(row["count"]) for row in rows])
    if times[0] != 0 or times[-1] < 6000 or np.any(np.diff(times) <= 0):
        raise ValueError(run["file"])
    edges = np.arange(0, 6001, 20)
    speed = -np.diff(np.interp(edges, times, counts)) * 3000 / CPR
    last = speed[-50:].reshape(10, 5).mean(axis=1)
    rpm = last.mean()
    if rpm <= 0:
        raise ValueError(f"No rotation: {run['file']}")
    drift = abs(last[:5].mean() - last[5:].mean())
    stable = drift <= max(2, rpm * 0.01) and np.ptp(last) <= max(4, rpm * 0.03)
    rise, settle = transient(edges, speed, rpm)
    samples = {int(row["meter_ms"]): row for row in rows[1:]}
    meter_times = np.array(sorted(samples))
    if np.max(np.diff(meter_times)) > 75:
        raise ValueError(f"Missing meter data: {run['file']}")
    def average(column):
        values = [float(samples[t][column]) for t in meter_times]
        knots = np.r_[5000, meter_times[(meter_times > 5000) & (meter_times < 6000)], 6000]
        return round(np.trapezoid(np.interp(knots, meter_times, values), knots / 1000), 6)

    pulse = np.array([int(v) for v in run["pulse_us"].split()])
    actual_hz = actual_duty = None
    if len(pulse):
        if len(pulse) != 16 or min(pulse) <= 0:
            raise ValueError(run["file"])
        # The first interval may contain a partial pulse at the FIFO boundary.
        pulse = pulse[2:]
        actual_hz = round(7e6 / pulse.sum(), 2)
        actual_duty = round(100 * pulse[::2].sum() / pulse.sum(), 3)
    return dict(voltage_set=float(run["voltage_set"]), block=int(run["block"]),
                hz_set=int(run["hz_set"]), duty_set=int(run["duty_set"]), file=run["file"],
                measured_hz=actual_hz, measured_duty_pct=actual_duty,
                rpm=round(rpm, 3), stable=bool(stable), drift=round(drift, 3),
                span=round(np.ptp(last), 3), voltage=average("V"), current=average("A"),
                power=average("W"), rise_ms=rise, settle_ms=settle,
                max_final_deviation_pct=round(100 * np.max(abs(speed[-50:] - rpm)) / rpm, 3)), speed


def load_runs():
    runs = {}
    for path in sorted(FOLDER.glob("runs-*.csv")):
        for run in read_csv(path):
            runs[run["voltage_set"], run["trial"]] = run
    return [reduce_run(run) for run in runs.values()]


def summarize(trials):
    groups = {}
    for trial in trials:
        key = (trial["voltage_set"], trial["hz_set"], trial["duty_set"])
        groups.setdefault(key, []).append(trial)
    summary = []
    for (voltage, hz, duty), group in sorted(groups.items()):
        row = dict(voltage_set=voltage, hz_set=hz, duty_set=duty, n=len(group),
                   stable_n=sum(t["stable"] for t in group))
        passing = [t["rpm"] for t in group if t["stable"]]
        row["stable_mean_rpm"] = round(float(np.mean(passing)), 2) if passing else None
        for field in ("measured_hz", "measured_duty_pct", "rpm", "voltage", "current",
                      "power", "rise_ms", "settle_ms"):
            values = [t[field] for t in group if t[field] is not None]
            row[field] = round(float(np.mean(values)), 5) if values else None
            if field in ("rpm", "power", "rise_ms", "settle_ms"):
                row[field + "_sd"] = round(float(np.std(values, ddof=1)), 5) if len(values) > 1 else None
            if field in ("rise_ms", "settle_ms"):
                row[field + "_n"] = len(values)
        summary.append(row)
    return summary


def plot(runs, summary, curves):
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False,
                         "axes.spines.top": False, "axes.spines.right": False})
    blue = "#006d84"
    orange = "#b95321"
    figure, axes = plt.subplots(2, 2, figsize=(12, 8.4))
    figure.subplots_adjust(top=0.82, bottom=0.11, left=0.09, right=0.97, wspace=0.27, hspace=0.5)
    figure.text(0.055, 0.94, "DC 모터의 전압·주파수·기동 응답", fontsize=19,
                color="#142c45", weight="bold")
    figure.text(0.055, 0.895, "MB365E   |   무부하   ·   조건별 5회   ·   6초 구동",
                color="#435870", fontsize=11)
    voltage = [row for row in summary if row["hz_set"] == 2000 and row["duty_set"] == 60]
    frequency = [row for row in summary if row["voltage_set"] == 8 and row["duty_set"] == 60]
    for axis in axes.flat:
        axis.grid(axis="y", color="#e2e8ed")
        axis.set_axisbelow(True)
    def steady(axis, rows, xkey, ykey, title, label):
        x = [r[xkey] for r in rows]
        y = [r[ykey] for r in rows]
        sd = [r[ykey + "_sd"] or 0 for r in rows]
        axis.set_title(title, loc="left", weight="bold", pad=10)
        axis.set_xlabel(label)
        if xkey == "measured_hz":
            axis.set_xscale("log", base=2)
            axis.set_xticks(x, [f"{v:,.0f}" for v in x])
        else:
            axis.set_xticks(x, [f"{v:.2f}" for v in x])
        axis.errorbar(x, y, yerr=sd, fmt="o-", color=blue, capsize=4, lw=2)
        axis.margins(x=0.1, y=0.25)
        for x1, y1, err in zip(x, y, sd):
            text = f"{y1:,.0f}" if ykey == "rpm" else f"{y1:.3f}"
            axis.annotate(text, (x1, y1 + err), xytext=(0, 6), textcoords="offset points",
                          ha="center", color=blue, fontsize=10)
    if len(voltage) > 1:
        steady(axes[0, 0], voltage, "voltage", "rpm", "전압과 회전 속도 (RPM)  ·  2 kHz, 60%", "드라이버 입력 전압 (V)")
    else:
        duty = read_csv(HERE / "A-8V-20261225-171447" / "summary.csv")
        axes[0, 0].set_title("듀티비와 회전 속도 (RPM)  ·  8 V, 2 kHz", loc="left", weight="bold", pad=10)
        axes[0, 0].set_xlabel("듀티비 (%)")
        axes[0, 0].errorbar([int(r["duty_pct"]) for r in duty], [float(r["mean_rpm"]) for r in duty],
                            yerr=[float(r["sd_rpm"]) for r in duty], fmt="o-", color=blue, lw=2, capsize=4)
    steady(axes[0, 1], frequency, "measured_hz", "rpm", "주파수와 회전 속도 (RPM)  ·  8 V, 60%", "실측 PWM 주파수 (Hz)")
    steady(axes[1, 0], frequency, "measured_hz", "power", "주파수와 입력 전력 (W)  ·  8 V, 60%", "실측 PWM 주파수 (Hz)")
    axis = axes[1, 1]
    axis.set_title("기동 시 상대 속도 (%)  ·  8 V, 2 kHz", loc="left", weight="bold", pad=10)
    axis.set_xlabel("기동 후 시간 (ms)")
    for duty, color in [(60, blue), (100, orange)]:
        normalized = [speed / row["rpm"] for row, speed in runs
                      if row["voltage_set"] == 8 and row["hz_set"] == 2000 and row["duty_set"] == duty]
        real = np.mean(normalized, axis=0)
        time_ms = np.arange(10, 800, 20)
        axis.plot(time_ms, real[:40] * 100, color=color, label=f"실측 {duty}%")
        axis.plot(time_ms, curves[duty][0][:40] * 100, color=color, ls="--", label=f"모델 {duty}%")
    axis.legend(loc="lower right", frameon=False, ncol=2, fontsize=9)
    figure.text(0.055, 0.02, "속도와 전력은 마지막 1초의 평균과 표본 표준편차를 표시합니다.  "
                "기동 그래프는 각 시행의 최종 속도 기준으로 환산한 20 ms 구간 평균입니다.",
                fontsize=10, color="#435870")
    figure.savefig(FOLDER / "CDE.png", dpi=170)
    plt.close(figure)


def report(summary, curves, duty_folder, threshold_folder):
    duty_rows = read_csv(duty_folder / "summary.csv")
    threshold_rows = read_csv(threshold_folder / "thresholds.csv")
    starts = [int(row["start_pct"]) for row in threshold_rows]
    stops = [int(row["stop_pct"]) for row in threshold_rows]
    mae = np.mean([abs(float(row["difference_pp"])) for row in duty_rows])
    voltage = [row for row in summary if row["hz_set"] == 2000 and row["duty_set"] == 60]
    frequency = [row for row in summary if row["voltage_set"] == 8 and row["duty_set"] == 60]
    response = [row for row in summary if row["voltage_set"] == 8 and row["hz_set"] == 2000]
    lines = [
        "# MB365E 모터 실측 결과",
        "",
        "2026년 12월 25일에 무부하 조건에서 한 방향으로 구동했다. Pico H가 MDD3A에 PWM을 공급하고 엔코더와 SEN0291로 회전 속도와 드라이버 입력 전력을 기록했다.",
        "",
        "## 듀티비와 기동·정지 경계",
        "",
        f"8 V 설정, 2 kHz에서 0~100%를 20%p 간격으로 5회씩 시험했다. 평균 회전 속도는 20%에서 {float(duty_rows[1]['mean_rpm']):,.0f} RPM, 100%에서 {float(duty_rows[-1]['mean_rpm']):,.0f} RPM이었다. 여섯 조건에서 100% 속도를 기준으로 환산한 실물과 OpenModelica 모델의 상대 속도는 평균 {mae:.2f}%p 차이가 났다.",
        "",
        f"1%p 간격으로 경계를 5회 탐색한 결과 기동 듀티비는 평균 {np.mean(starts):.1f}%, 정지 듀티비는 평균 {np.mean(stops):.1f}%였다. 두 경계의 평균 차이는 {np.mean(starts) - np.mean(stops):.1f}%p였다.",
        "",
        f"[듀티비별 측정](../{duty_folder.name}/실험%20A%20결과.md) · [기동·정지 경계](../{threshold_folder.name}/thresholds.csv)",
        "",
        "## 전압에 따른 속도와 전력",
        "",
        "PWM은 2 kHz, 60%로 설정했다. 전압은 마지막 1초의 드라이버 입력 실측 평균이다.",
        "",
        "| 설정 (V) | 실측 (V) | 평균 RPM ± 표준편차 | 입력 전력 (W) | 안정 기준 통과 | 통과한 시행의 평균 RPM |",
        "| ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    def steady(row):
        stable = f"{row['stable_mean_rpm']:,.1f}" if row["stable_mean_rpm"] else "—"
        return (f"{row['rpm']:,.1f} ± {row['rpm_sd']:.1f} | {row['power']:.3f} | "
                f"{row['stable_n']}/5 | {stable} |")
    for row in voltage:
        lines.append(f"| {row['voltage_set']:g} | {row['voltage']:.3f} | {steady(row)}")
    lines.extend([
        "", "## 주파수에 따른 속도와 전력", "",
        "전원 설정은 8 V, 듀티비는 60%였다. Pico 내부에서 GP6 핀의 신호를 1 µs 간격으로 읽었다. 첫 주기를 제외한 7주기의 HIGH·LOW 시간을 사용해 실제 주파수와 듀티비를 계산했다.",
        "",
        "| 설정 (Hz) | 실측 (Hz) | 듀티비 (%) | 평균 RPM ± 표준편차 | 입력 전력 (W) | 안정 기준 통과 | 통과한 시행의 평균 RPM |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in frequency:
        lines.append(f"| {row['hz_set']:,} | {row['measured_hz']:,.1f} | "
                     f"{row['measured_duty_pct']:.2f} | {steady(row)}")
    low, high = frequency[0], frequency[-1]
    rpm_change = 100 * (1 - high["rpm"] / low["rpm"])
    power_change = 100 * (1 - high["power"] / low["power"])
    lines.extend([
        "", f"500 Hz에서 8 kHz로 올렸을 때 평균 속도는 {rpm_change:.1f}%, 입력 전력은 {power_change:.1f}% 감소했다. 무부하에서 측정한 전력에는 드라이버의 소비 전력이 포함된다.",
        "", "## 기동 응답", "",
        "8 V, 2 kHz 설정에서 정지 상태로 시작했다. 최종 속도의 10%에서 90%까지 걸린 시간은 20 ms 구간 평균의 최초 통과 시각을 보간해 추정했다. 가상 실험에도 같은 시간 구간을 적용했다.",
        "",
        "| 듀티비 | 실측 상승 시간 (ms) | 모델 상승 시간 (ms) | 실측 안정화 확인 | 모델 안정화 (ms) |",
        "| ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in response:
        duty = row["duty_set"]
        lines.append(f"| 0→{duty}% | {row['rise_ms']:.1f} ± {row['rise_ms_sd']:.1f} | "
                     f"{curves[duty][1]:.1f} | {row['settle_ms_n']}/5 | {curves[duty][2]} |")
    lines.extend([
        "",
        "안정화는 최종 속도의 ±2% 범위에 진입한 뒤 1초 이상 유지하면서 기록 끝까지 벗어나지 않을 때로 정했다. 20 ms 구간의 변동으로 이 조건을 만족하지 못하면 안정화 시각을 공란으로 남겼다.",
        "",
        "![전압·주파수·기동 응답](CDE.png)",
        "",
        "## 측정 범위",
        "",
        f"전압·주파수·기동 시험은 {sum(r['n'] for r in summary)}회였다. 8 V에서 얻은 2 kHz·60%의 5개 기록을 세 분석에 공통으로 사용했다. 시행당 6초 구동 후 정지를 확인했다. 전체 평균에는 완료한 5회를 모두 포함했다. 마지막 두 0.5초 평균의 차이와 100 ms 구간의 속도 범위에 각각 1%, 3% 기준을 적용해 통과 횟수도 기록했다.",
        "",
        "엔코더는 회전당 1,328.45계수로 계산했다. 입력 전력은 센서 취득 시각에 따라 마지막 1초를 시간 가중 평균했다. 가상 실험에서는 100 V 전원과 팬 부하를 사용해 두 시스템의 상대 속도와 기동 경향을 비교했다.",
        "",
        "[조건별 통계](summary.csv) · [시행별 통계](trials.csv) · [원본 모델](../../../results/time_series.csv)",
    ])
    if len(voltage) < 3:
        missing = [f"{v:g} V" for v in (5, 6.5) if v not in {r["voltage_set"] for r in voltage}]
        lines.insert(2, f"전압별 비교에 남은 설정은 {', '.join(missing)}이다.\n")
    (FOLDER / "실험 종합 결과.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, default=FOLDER)
    parser.add_argument("--duty-folder", type=Path, default=HERE / "A-8V-20261225-171447")
    parser.add_argument("--threshold-folder", type=Path, default=HERE / "B-8V-20261225-172402")
    args = parser.parse_args()
    FOLDER = args.folder
    runs = load_runs()
    trials = [row for row, _ in runs]
    if trials:
        summary = summarize(trials)
        write_csv(FOLDER / "trials.csv", trials)
        write_csv(FOLDER / "summary.csv", summary)
        print(len(trials))
        if len(trials) >= 30 and all(row["n"] == 5 for row in summary):
            curves = model_curves()
            plot(runs, summary, curves)
            report(summary, curves, args.duty_folder, args.threshold_folder)
