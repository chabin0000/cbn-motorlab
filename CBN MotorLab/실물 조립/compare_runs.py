"""Compare two independent MotorLab sessions without changing the original results."""

import argparse
import csv
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parent
FIRST_A = ROOT / "A-8V-20261225-171447"
FIRST_B = ROOT / "B-8V-20261225-172402"
FIRST_CDE = ROOT / "CDE"
SECOND_CDE = ROOT / "CDE-2"


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def trial_groups(folder, duty):
    rows = read_csv(folder / "trials.csv")
    groups = {}
    for row in rows:
        if duty:
            key = (8.0, 2000, int(row["duty_pct"]))
        else:
            key = (float(row["voltage_set"]), int(row["hz_set"]), int(row["duty_set"]))
        groups.setdefault(key, []).append(row)
    for key, group in groups.items():
        if sorted(int(row["block"]) for row in group) != [1, 2, 3, 4, 5]:
            raise ValueError(f"Incomplete trials in {folder.name} for {key}")
    return groups


def compare(first, second, duty):
    groups1, groups2 = trial_groups(first, duty), trial_groups(second, duty)
    if groups1.keys() != groups2.keys():
        raise ValueError(f"Conditions differ: {first.name}, {second.name}")
    results = []
    for key, a in sorted(groups1.items()):
        b = groups2[key]
        volts, hz, pct = key
        result = dict(test="A" if duty else "CDE", voltage_set=volts, hz_set=hz, duty_pct=pct)
        for name, group in [("first", a), ("second", b)]:
            result[f"{name}_stable"] = sum(row["stable"] == "True" for row in group)
            result[f"{name}_volts"] = mean(float(row["voltage_V" if duty else "voltage"]) for row in group)
            result[f"{name}_rpm"] = mean(float(row["rpm"]) for row in group)
            result[f"{name}_watts"] = mean(float(row["power_W" if duty else "power"]) for row in group)
        combined = a + b
        speeds = [float(row["rpm"]) for row in combined]
        result["rpm_change"] = result["second_rpm"] - result["first_rpm"]
        result["mean_rpm"] = mean(speeds)
        result["sd_rpm"] = stdev(speeds)
        result["stable_n"] = result["first_stable"] + result["second_stable"]
        result["mean_watts"] = mean(float(row["power_W" if duty else "power"]) for row in combined)
        result["measured_hz"] = ""
        result["rise_ms"] = ""
        result["rise_sd_ms"] = ""
        if not duty:
            if pct == 60:
                result["measured_hz"] = mean(float(row["measured_hz"]) for row in combined)
            rise = [float(row["rise_ms"]) for row in combined if row["rise_ms"]]
            if len(rise) == 10:
                result["rise_ms"] = mean(rise)
                result["rise_sd_ms"] = stdev(rise)
        results.append(result)
    return results


def thresholds(folder):
    rows = read_csv(folder / "thresholds.csv")
    if len(rows) != 5:
        raise ValueError(f"Missing thresholds: {folder}")
    return [(int(row["start_pct"]), int(row["stop_pct"])) for row in rows]


def motion_at_12(folder):
    samples = read_csv(folder / "samples.csv")
    results = []
    for repeat in range(1, 6):
        data = [r for r in samples if int(r["repeat"]) == repeat and r["duty_pct"] == "12"]
        for test in ("up", "down"):
            group = [int(r["count"]) for r in data if r["test"] == test]
            if not group:
                raise ValueError(f"Missing 12% record: {folder} {repeat} {test}")
            results.append(abs(group[-1] - group[0]) / 1328.45)
    return results


def draw_comparison(duty, model, limits):
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.family": "Malgun Gothic", "axes.unicode_minus": False,
                         "axes.spines.top": False, "axes.spines.right": False})
    figure, (left, right) = plt.subplots(1, 2, figsize=(12, 5.6))
    figure.subplots_adjust(top=0.75, left=0.08, right=0.96, bottom=0.19, wspace=0.28)
    figure.text(0.045, 0.92, "PWM 듀티비에 따른 회전 속도와 기동·정지 경계",
                weight="bold", fontsize=18, color="#142c45")
    figure.text(0.045, 0.85, "MB365E   |   8 V 설정   ·   2 kHz   ·   무부하   ·   세트별 5회",
                fontsize=11, color="#435870")
    blue, orange = "#006d84", "#b95321"
    x = [r["duty_pct"] for r in duty]
    for key, style, color, title in [("first_rpm", "o-", blue, "1차"), ("second_rpm", "s--", orange, "2차")]:
        left.plot(x, [r[key] for r in duty], style, color=color, label=title, lw=1.8, markersize=5)
    left.set_title("듀티비별 평균 속도 (RPM)", loc="left", weight="bold", pad=10)
    left.set_xlabel("듀티비 (%)")
    left.set_xticks(x)
    left.set_ylim(-100, 4500)
    left.legend(loc="upper left", frameon=False)
    right.set_title("기동·정지 듀티비 (%)", loc="left", weight="bold", pad=10)
    right.set_xlabel("반복 번호")
    right.set_xticks(range(1, 11))
    right.set_yticks(range(9, 16))
    right.set_ylim(8.7, 15.3)
    right.axvline(5.5, color="#929eaa", ls=":", lw=1.4)
    for index, (start, stop) in enumerate(limits, 1):
        right.plot([index, index], [stop, start], color="#c4d0da", lw=2)
        right.plot(index, start, "o", color=blue, label="기동" if index == 1 else None)
        right.plot(index, stop, "s", color=orange, label="정지" if index == 1 else None)
    right.legend(loc="upper center", ncol=2, frameon=False)
    for axis in (left, right):
        axis.grid(axis="y", color="#e2e8ed")
        axis.set_axisbelow(True)
    figure.text(0.045, 0.045, "첫 5회는 1차, 다음 5회는 2차 실험이다. 기동은 정지 상태에서, 정지는 20%에서 듀티비를 낮추면서 측정했다.",
                fontsize=10, color="#435870")
    figure.savefig(SECOND_CDE / "repeat.png", dpi=160)
    plt.close(figure)


def write_report(second_a, second_b, duty, cde, limits):
    starts, stops = zip(*limits)
    voltages = [r for r in cde if r["hz_set"] == 2000 and r["duty_pct"] == 60]
    frequencies = [r for r in cde if r["voltage_set"] == 8 and r["duty_pct"] == 60]
    responses = [r for r in cde if r["voltage_set"] == 8 and r["hz_set"] == 2000]
    stable = sum(r["stable_n"] for r in duty + cde)
    model = read_csv(FIRST_A / "summary.csv")
    draw_comparison(duty, model, limits)
    differences = [r["mean_rpm"] / duty[-1]["mean_rpm"] * 100 - float(m["model_pct"])
                   for r, m in zip(duty, model)]
    lines = [
        "# MB365E 두 차례 실측 비교",
        "",
        "2026년 12월 25일에 같은 모터를 무부하로 한 방향 구동했다. 각 세트에서는 조건마다 6초씩 5회 측정했다. 표의 RPM과 입력 전력은 마지막 1초의 평균이다. 실측 전압은 드라이버 입력에서 측정했다.",
        "",
        "![두 세트의 듀티비별 속도와 기동·정지 경계](repeat.png)",
        "",
        "## 듀티비와 속도",
        "",
        "전원 설정 8 V, PWM 설정 2 kHz에서 측정했다. 두 세트의 평균 회전수를 100% 듀티비 기준으로 환산해 OpenModelica 결과와 비교했다.",
        "",
        "| 듀티비 | 1차 RPM | 2차 RPM | 10회 평균 ± 표준편차 (RPM) | 실측 상대 속도 | 모델 상대 속도 |",
        "| ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    def speeds(row):
        return (f"{row['first_rpm']:,.1f} | {row['second_rpm']:,.1f} | "
                f"{row['mean_rpm']:,.1f} ± {row['sd_rpm']:.1f}")

    for row, old in zip(duty, model):
        relative = 100 * row["mean_rpm"] / duty[-1]["mean_rpm"]
        lines.append(f"| {row['duty_pct']}% | {speeds(row)} | {relative:.2f}% | {float(old['model_pct']):.2f}% |")
    lines.extend([
        "",
        f"여섯 조건에서 실측과 모델의 상대 속도 차이는 절댓값 기준 평균 {mean(map(abs, differences)):.2f}%p였다. 모델은 100 V 전원과 팬 부하를 적용했고 실물은 약 8 V에서 별도 축 부하 없이 측정했다.",
        "",
        "## 기동과 정지",
        "",
        f"정지 상태에서 기동한 듀티비는 {min(starts)}~{max(starts)}%, 회전 중 낮춰서 멈춘 듀티비는 {min(stops)}~{max(stops)}%였다. 10회 평균은 각각 {mean(starts):.1f}%와 {mean(stops):.1f}%로, 차이는 {mean(starts) - mean(stops):.1f}%p였다.",
        "",
        "| 세트 | 기동 듀티비 5회 (%) | 정지 듀티비 5회 (%) |",
        "| --- | --- | --- |",
    ])
    for index in (0, 1):
        up = ", ".join(map(str, starts[5*index:5*index+5]))
        down = ", ".join(map(str, stops[5*index:5*index+5]))
        lines.append(f"| {index+1}차 | {up} | {down} |")
    travel = motion_at_12(FIRST_B) + motion_at_12(second_b)
    carried = sum(v >= 0.25 for v in travel[1::2])
    starts_at_12 = sum(v == 12 for v in starts)
    lines.extend([
        "",
        f"12%에서 정지 상태로 출발한 횟수는 {starts_at_12}/10회였다. 반면 20%에서 시작해 듀티비를 낮추면 12% 구간에서 {carried}/10회 모두 0.25회전 이상 움직였다. 기동과 정지의 경계가 다르게 나타나는 히스테리시스다.",
        "",
        "기동 판정에는 같은 방향으로 0.25초 이상 계속 돌면서 0.25회전 이상 움직였다는 조건을 적용했다. 정지 판정에는 0.5초간 엔코더 계수가 변하지 않았다는 조건을 적용했다.",
    ])
    lines.extend([
        "", "## 전압과 속도", "",
        "PWM 설정은 2 kHz, 60%였다. 같은 전압 설정에서도 실제 드라이버 입력에 차이가 있었다.",
        "",
        "| 설정 (V) | 1차 실측 (V) | 2차 실측 (V) | 1차 RPM | 2차 RPM | 10회 평균 ± 표준편차 (RPM) |",
        "| ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in voltages:
        lines.append(f"| {row['voltage_set']:g} | {row['first_volts']:.3f} | {row['second_volts']:.3f} | {speeds(row)} |")
    lines.extend([
        "", "## 주파수와 입력 전력", "",
        "전원 설정은 8 V, 듀티비는 60%였다. 주파수는 Pico에서 GP6의 신호를 직접 읽어 구했다.",
        "",
        "| 실측 주파수 (Hz) | 1차 RPM | 2차 RPM | 10회 평균 ± 표준편차 (RPM) | 1차 입력 (W) | 2차 입력 (W) |",
        "| ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for row in frequencies:
        lines.append(f"| {row['measured_hz']:,.1f} | {speeds(row)} | {row['first_watts']:.3f} | {row['second_watts']:.3f} |")
    low, high = frequencies[0], frequencies[-1]
    drop_rpm = 100 * (1 - high["mean_rpm"] / low["mean_rpm"])
    drop_power = 100 * (1 - high["mean_watts"] / low["mean_watts"])
    lines.extend([
        "",
        f"500 Hz 설정에서 8 kHz 설정으로 올렸을 때 두 세트의 평균 속도는 {drop_rpm:.1f}%, 드라이버 입력 전력은 {drop_power:.1f}% 감소했다.",
        "",
        "## 기동 응답",
        "",
        "8 V 설정, 2 kHz에서 최종 속도의 10%에서 90%까지 걸린 시간을 20 ms 구간별 평균 속도로 추정했다.",
        "",
        "| 듀티비 | 10회 평균 상승 시간 ± 표준편차 (ms) |",
        "| ---: | ---: |",
    ])
    for row in responses:
        lines.append(f"| 0→{row['duty_pct']}% | {row['rise_ms']:.1f} ± {row['rise_sd_ms']:.1f} |")
    response_rows = [r for folder in (FIRST_CDE, SECOND_CDE) for r in read_csv(folder / "trials.csv")
                     if float(r["voltage_set"]) == 8 and int(r["hz_set"]) == 2000]
    confirmed = sum(bool(row["settle_ms"]) for row in response_rows)
    lines.extend([
        "",
        f"기동 응답 20회 중 20 ms 구간별 속도가 최종 속도 ±2% 범위에 들어간 뒤 끝까지 1초 이상 유지된 사례는 {confirmed}회였다. 상승 시간은 20 ms 구간을 보간한 추정치다.",
    ])
    lines.extend([
        "", "## 기록과 판정", "",
        f"6초 구동 기록 140개 중 {stable}개가 마지막 1초의 속도 안정 기준을 통과했다. 전체 평균에는 완료한 모든 시행을 넣었다. 각 세트에서 8 V·2 kHz·60%의 기록 5개를 전압, 주파수, 기동 응답 비교에 공통으로 사용했다.",
        "",
        "[조건별 비교 CSV](comparison.csv) · [1차 보고서](../CDE/실험%20종합%20결과.md) · [2차 보고서](실험%20종합%20결과.md)",
        "",
        f"[2차 듀티비 기록](../{second_a.name}/trials.csv) · [2차 기동·정지 기록](../{second_b.name}/thresholds.csv) · [2차 전압·주파수·기동 응답 기록](trials.csv)",
    ])
    (SECOND_CDE / "재측정 비교.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("second_a", type=Path)
    parser.add_argument("second_b", type=Path)
    args = parser.parse_args()
    duty = compare(FIRST_A, args.second_a, True)
    cde = compare(FIRST_CDE, SECOND_CDE, False)
    limits = thresholds(FIRST_B) + thresholds(args.second_b)
    if len(duty) != 6 or len(cde) != 8:
        raise ValueError("Incomplete conditions")
    with (SECOND_CDE / "comparison.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(duty[0]))
        writer.writeheader()
        for row in duty + cde:
            writer.writerow({k: round(v, 5) if isinstance(v, float) else v for k, v in row.items()})
    write_report(args.second_a, args.second_b, duty, cde, limits)


if __name__ == "__main__":
    main()
