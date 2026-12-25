"""Reduce completed six-second trials and compare with the OpenModelica model."""

import argparse
import csv
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def save_rows(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def summarize(folder, run):
    rows = read_rows(folder / run["file"])
    duty = int(run["duty_pct"])
    if run["status"] != "DONE" or any(int(row["duty_pct"]) != duty for row in rows):
        raise ValueError(run["file"])
    times = np.array([int(row["time_ms"]) for row in rows])
    counts = np.array([int(row["quadrature_count"]) for row in rows])
    cpr = float(rows[0]["counts_per_rev"])
    if (times[0] <= 0 or times[-1] < 6000 or np.any(np.diff(times) <= 0)
            or np.any(np.diff(np.r_[0, times]) > 150)
            or any(float(row["counts_per_rev"]) != cpr for row in rows)):
        raise ValueError(f"Timing or encoder calibration: {run['file']}")

    # Align the asynchronous reports to ten equal windows using cumulative counts.
    edges = np.arange(5000, 6001, 100)
    speeds = np.diff(np.interp(edges, times, counts)) * 600 / cpr
    signed = speeds.mean()
    rpm = abs(signed)
    drift = abs(speeds[:5].mean() - speeds[5:].mean())
    span = np.ptp(speeds)
    stable = drift <= max(2, rpm * 0.01) and span <= max(4, rpm * 0.03)
    if (duty and signed >= 0) or (not duty and int(run["stopped_count"]) != int(run["initial_count"])):
        raise ValueError(f"Unexpected motion: {run['file']}")

    def integrate(column, start):
        values = np.array([float(row[column]) for row in rows])
        if not np.isfinite(values).all():
            raise ValueError(run["file"])
        # Estimate the unsampled interval between command and first report at the first value.
        knots = np.r_[start, times[(times > start) & (times < 6000)], 6000]
        return np.trapezoid(np.interp(knots, times, values), knots / 1000)

    return dict(trial=int(run["trial"]), block=int(run["block"]), duty_pct=duty,
                rpm_signed=round(signed, 3), rpm=round(rpm, 3),
                drift_rpm=round(drift, 3), span_rpm=round(span, 3), stable=bool(stable),
                voltage_V=round(integrate("driver_voltage_V", 5000), 5),
                current_A=round(integrate("supply_current_A", 5000), 5),
                power_W=round(integrate("input_power_W", 5000), 5),
                energy_est_J=round(integrate("input_power_W", 0), 5),
                samples=len(rows), first_ms=int(times[0]), last_ms=int(times[-1]))


def compare(trials):
    source = Path(__file__).resolve().parents[2] / "results" / "steady_state.csv"
    model = {int(row["duty_percent"]): float(row["steady_rpm"]) for row in read_rows(source)}
    duties = list(range(0, 101, 20))
    for block in range(1, 6):
        if sorted(row["duty_pct"] for row in trials if row["block"] == block) != duties:
            raise ValueError(f"Block {block} incomplete")
    if len(trials) != 30 or len({row["trial"] for row in trials}) != 30:
        raise ValueError("Expected 30 distinct trials")
    groups = {duty: [row for row in trials if row["duty_pct"] == duty] for duty in duties}
    reference = np.mean([row["rpm"] for row in groups[100]])
    summary = []
    for duty, group in groups.items():
        speeds = [row["rpm"] for row in group]
        mean = np.mean(speeds)
        relative = mean / reference * 100
        # The model's zero-duty residual is numerical noise.
        simulated = model[duty] / model[100] * 100 if duty else 0.0
        summary.append(dict(duty_pct=duty, n=len(group), stable_n=sum(row["stable"] for row in group),
                            mean_rpm=round(mean, 2), sd_rpm=round(np.std(speeds, ddof=1), 2),
                            relative_pct=round(relative, 4), model_pct=round(simulated, 4),
                            difference_pp=round(relative - simulated, 4),
                            **{key: round(np.mean([row[key] for row in group]), 5)
                               for key in ("voltage_V", "current_A", "power_W", "energy_est_J")}))
    return summary


def plot(folder, summary):
    plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False,
                         "axes.spines.right": False, "axes.spines.top": False,
                         "axes.spines.left": False, "axes.spines.bottom": False})
    figure, (actual, relative) = plt.subplots(1, 2, figsize=(12.4, 5.5))
    figure.subplots_adjust(left=0.08, right=0.968, top=0.755, bottom=0.2, wspace=0.24)
    figure.text(0.05, 0.92, "PWM 듀티비에 따른 DC 모터 회전 속도",
                fontsize=19, weight="bold", color="#142c45")
    figure.text(0.05, 0.85, "MB365E   |   무부하   ·   전원 설정 8 V   ·   PWM 설정 2 kHz"
                "   ·   조건별 5회   ·   6초 중 마지막 1초 평균", color="#435870", fontsize=11)
    duties = [row["duty_pct"] for row in summary]
    measured = [row["mean_rpm"] for row in summary]
    deviations = [row["sd_rpm"] for row in summary]
    blue = "#006d84"
    for axis in (actual, relative):
        axis.set_xticks(duties)
        axis.set_xlim(-5, 105)
        axis.set_xlabel("듀티비 (%)", labelpad=7)
        axis.tick_params(length=0, pad=6, colors="#435870")
        axis.grid(axis="y", color="#e2e8ed")
        axis.set_axisbelow(True)
    actual.set_title("실측 회전수 (RPM)", loc="left", pad=10, weight="bold")
    actual.set_ylim(-150, 4600)
    actual.set_yticks(range(0, 4500, 1000))
    actual.errorbar(duties, measured, yerr=deviations, capsize=4, fmt="o-", color=blue, lw=2)
    for x, y in zip(duties, measured):
        actual.annotate(f"{y:,.0f}", (x, y), xytext=(0, 10), textcoords="offset points",
                        ha="center", color=blue, weight="bold", fontsize=10)
    relative.set_title("100% 듀티비 기준 상대 속도 (%)", loc="left", pad=10, weight="bold")
    relative.set_ylim(-4, 109)
    relative.set_yticks(duties)
    relative.plot(duties, [row["relative_pct"] for row in summary], "o-", color=blue,
                  lw=2, label="실측")
    relative.plot(duties, [row["model_pct"] for row in summary], "s--", color="#b95321",
                  lw=1.7, markersize=5, label="OpenModelica")
    relative.legend(loc="upper left", frameon=False)
    figure.text(0.05, 0.043, "왼쪽 오차 막대는 반복 측정의 표본 표준편차(±1 SD)입니다.  "
                "오른쪽은 실측과 모델의 속도를 각각 100% 조건의 속도로 나눈 값입니다.",
                color="#435870", fontsize=10)
    figure.savefig(folder / "duty-rpm.png", dpi=180)
    plt.close(figure)


def write_report(folder, trials, summary):
    stable = sum(t["stable"] for t in trials)
    mae = np.mean([abs(row["difference_pp"]) for row in summary])
    biggest = max(summary, key=lambda row: abs(row["difference_pp"]))
    low, high = summary[1], summary[-1]
    voltage = [t["voltage_V"] for t in trials]
    table = [
        "| 듀티비 | 평균 RPM | 표준편차 (RPM) | 실측 상대 속도 | 모델 상대 속도 | 실측 − 모델 (%p) | 입력 전력 (W) | 6초 에너지 추정 (J) |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in summary:
        difference = f"{row['difference_pp']:+.2f}" if row["difference_pp"] else "0.00"
        table.append(
            f"| {row['duty_pct']}% | {row['mean_rpm']:,.2f} | {row['sd_rpm']:.2f} | "
            f"{row['relative_pct']:.2f}% | {row['model_pct']:.2f}% | {difference} | "
            f"{row['power_W']:.3f} | {row['energy_est_J']:.3f} |")
    report = f"""# PWM 듀티비와 DC 모터 회전 속도

2026년 12월 25일에 MB365E 모터를 무부하로 구동했다. 0%에서는 5회 모두 정지했고, 20%에서는 5회 모두 정지 상태에서 기동했다. 듀티비를 20%에서 100%로 높이자 평균 회전 속도는 {low['mean_rpm']:,.1f} RPM에서 {high['mean_rpm']:,.1f} RPM으로 증가했다. 총 30회 중 {stable}회가 속도 안정 기준을 통과했다.

![듀티비에 따른 회전 속도와 모델 비교](duty-rpm.png)

{chr(10).join(table)}

## 가상 실험과의 비교

실물과 OpenModelica 모델에서 각각 100% 듀티비의 정상상태 속도를 기준으로 상대 속도를 구했다. 여섯 조건의 평균절대차는 {mae:.2f}%p였다. 가장 큰 차이는 {biggest['duty_pct']}%에서 나타났다. 실측은 {biggest['relative_pct']:.2f}%, 모델은 {biggest['model_pct']:.2f}%였다. 모델은 100 V와 팬 부하를 사용했고 실물은 약 7.8 V에서 축에 별도 부하를 달지 않았다. 이 조건 차이를 고려해 두 곡선의 경향을 비교했다.

## 측정과 계산

- Raspberry Pi Pico H에서 MDD3A를 한 방향으로 구동했다. PWM 설정 주파수는 2 kHz이고 0%와 100%는 일정 출력이다. 전원 설정은 8 V였고 마지막 1초의 평균 드라이버 입력 전압은 시행별로 {min(voltage):.3f}~{max(voltage):.3f} V였다.
- 여섯 듀티비를 무작위 순서로 한 번씩 측정하는 과정을 5회 반복했다. 한 시행은 6초이며, 0.5초 이상 엔코더 계수가 변하지 않는 것을 확인하고 시작했다. 각 시행 후 정지 확인을 거쳐 5초간 쉬었다.
- 회전당 1,328.45계수를 적용했다. 5~6초에 누적 계수를 100 ms 간격으로 선형 보간하고 구간별 회전 속도 10개의 평균을 구했다. 엔코더 부호는 회전 방향을 나타낸다. 표는 속도의 절댓값과 5회 반복의 표본 표준편차를 보여준다.
- 마지막 두 0.5초 평균의 차이가 2 RPM과 평균 속도의 1% 중 큰 값 이하여야 한다. 동시에 100 ms 구간 속도의 최댓값과 최솟값 차이가 4 RPM과 평균 속도의 3% 중 큰 값 이하여야 한다.
- SEN0291에서 읽은 드라이버 입력 전압과 전류의 곱을 시간에 따라 적분했다. 평균 전력은 마지막 1초 기준이다. 6초 에너지는 첫 표본 이전 구간에 첫 측정값을 적용한 추정치다. 0%에서도 드라이버 입력 전력이 측정됐다.

[시행 순서와 원본 파일명](runs.csv) · [시행별 통계](trials.csv) · [조건별 요약](summary.csv) · [모델 원본](../../../results/steady_state.csv)
"""
    (folder / "실험 A 결과.md").write_text(report, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    trials = [summarize(args.folder, row) for row in read_rows(args.folder / "runs.csv")]
    save_rows(args.folder / "trials.csv", trials)
    if len(trials) < 30:
        print(f"{len(trials)}/30")
        return
    summary = compare(trials)
    save_rows(args.folder / "summary.csv", summary)
    plot(args.folder, summary)
    write_report(args.folder, trials, summary)


if __name__ == "__main__":
    main()
