# PWM에 따른 DC 모터의 회전 특성

MB365E 모터를 무부하로 구동해 PWM 듀티비와 회전 속도, 기동과 정지의 경계, 전압과 주파수의 영향을 조사했다. 2026년 12월 25일에 두 차례 측정한 결과를 11월 5일의 OpenModelica 가상 실험과 비교했다.

[실험 보고서 PDF](report/MotorLab.pdf) · [편집 가능한 Word 문서](report/MotorLab.docx) · [1차와 2차 비교](CBN%20MotorLab/실물%20조립/CDE-2/재측정%20비교.md) · [조건별 비교 CSV](CBN%20MotorLab/실물%20조립/CDE-2/comparison.csv)


## 자료 바로가기

- [최종 탐구보고서 PDF](report/MotorLab.pdf) · [Word](report/MotorLab.docx)
- [실물 실험 종합 결과](CBN%20MotorLab/실물%20조립/CDE-2/실험%20종합%20결과.md) · [재측정 비교](CBN%20MotorLab/실물%20조립/CDE-2/재측정%20비교.md) · [측정값 요약 CSV](CBN%20MotorLab/실물%20조립/CDE-2/summary.csv)
- [가상실험 결과 정리](실험_결과_정리.md) · [온라인 발표자료](https://pwm-motor-lab-2026.web.app/?v=motor-20261112) · [발표자료 파일](presentation/)

## 관찰한 결과

8 V 설정과 2 kHz PWM에서 듀티비를 높이면 회전 속도가 증가했다. 듀티비 20%에서 평균 601.4 RPM, 100%에서 4,021.3 RPM이었다. 실물과 가상 모델의 속도를 각각 100% 조건의 속도로 나눠 비교했을 때 여섯 조건의 평균절대차는 2.58%p였다.

![듀티비와 회전 속도](report/duty.png)

12%에서 정지한 모터는 10회 중 2회 기동했다. 20%에서 출발한 뒤 12%까지 낮추면 10회 모두 회전을 유지했다. 기동과 정지의 평균 경계는 각각 13.0%와 10.1%였다.

![기동과 정지의 경계](report/thresholds.png)

8 V 설정에서 듀티비를 60%로 고정하고 주파수를 500 Hz에서 8 kHz로 올리자 평균 속도는 3.3%, 드라이버 입력 전력은 40.0% 감소했다. 입력 전력에는 드라이버 자체 소비 전력이 포함된다.

## 실험 기록

[실물 조립 폴더](CBN%20MotorLab/실물%20조립/)에 Pico 제어 코드, PC 수집 코드, 실측 CSV와 분석 결과가 있다.

| 실험 | 1차 | 2차 |
| --- | --- | --- |
| 듀티비별 속도, 각 30회 | [A 1차](CBN%20MotorLab/실물%20조립/A-8V-20261225-171447/) | [A 2차](CBN%20MotorLab/실물%20조립/A-8V-20261225-175006/) |
| 기동과 정지, 각 5세트 | [B 1차](CBN%20MotorLab/실물%20조립/B-8V-20261225-172402/) | [B 2차](CBN%20MotorLab/실물%20조립/B-8V-20261225-175605/) |
| 전압, 주파수, 기동 응답, 각 40회 | [CDE 1차](CBN%20MotorLab/실물%20조립/CDE/) | [CDE 2차](CBN%20MotorLab/실물%20조립/CDE-2/) |

- A의 `runs.csv`와 CDE의 `runs-*.csv`는 분석에 사용한 시행과 원본 파일의 대응표다. `trials.csv`에는 시행별 결과와 안정 판정이 있다. 6초 구동 140회 중 132회가 마지막 1초의 속도 안정 기준을 통과했다. 평균은 140회를 모두 포함한다.
- CDE에서 8 V, 2 kHz, 60%로 측정한 세트별 5개 기록은 전압, 주파수, 기동 응답 비교에 공통으로 사용했다. 첫 번째 1 kHz 시험은 정지 확인 중 센서 값이 비어 재측정했다. 최초 기록 `20261225-173602-8V-03-1000Hz-60pct.csv`도 보존했으며 집계에는 재측정분만 사용했다.
- B의 `samples.csv`에서 반복 번호 0은 예비 탐색이다. `thresholds.csv`는 1%p 간격의 정밀 시험 결과다. `pilot-*.csv`는 본 실험 전의 시운전 기록이다.
- [가상 실험 설정](results/experiment_conditions.json), [정상상태 속도](results/steady_state.csv), [시계열](results/time_series.csv), [수치 검증](results/verification.csv)과 [가상 실험 기록](실험_결과_정리.md)을 함께 제공한다.

## 실측 자료에서 그래프 다시 그리기

Python 3.14, NumPy 2.5.3, Matplotlib 3.11.2, pySerial 3.5로 실행했다. 한글 그래프에는 맑은 고딕이나 Noto Sans CJK KR 글꼴이 필요하다. 다음 명령은 저장된 자료만 읽으며 하드웨어를 구동하지 않는다.

```powershell
python -m pip install numpy==2.5.3 matplotlib==3.11.2 pyserial==3.5
python report/plot.py
```

`report/plot.py`는 기록된 엔코더 계수에서 속도를 다시 계산하고, 전력과 PWM 주파수, 기동·정지 경계를 검증한다. 실측과 가상 실험을 비교한 그래프 네 개와 `report/report_data.json`을 생성한다.

원본에서 각 실험의 요약 CSV와 분석 보고서를 다시 생성하려면 실물 조립 폴더에서 다음 명령을 실행한다.

```powershell
cd "CBN MotorLab/실물 조립"
python analyze_a.py A-8V-20261225-171447
python analyze_a.py A-8V-20261225-175006
python analyze_cde.py
python analyze_cde.py --folder CDE-2 --duty-folder A-8V-20261225-175006 --threshold-folder B-8V-20261225-175605
python compare_runs.py A-8V-20261225-175006 B-8V-20261225-175605
```

## 가상 실험과 실물 제어 코드

[모델](PWMExperiment.mo)은 [Modelica Standard Library 4.1.0](https://github.com/modelica/ModelicaStandardLibrary/tree/v4.1.0)의 HBridge_DC_Drive 예제에 팬 부하를 연결한 구성이다. [실행 코드](run_experiment.py)는 OpenModelica 1.27.2에서 여섯 듀티비와 세 가지 계산 간격을 조합해 18회 실행한다. Windows에서는 WSL Ubuntu의 `omc`를 사용한다. 라이브러리의 압축을 푼 경로를 지정해 저장소 루트에서 실행한다.

```powershell
python run_experiment.py --msl /path/to/ModelicaStandardLibrary-4.1.0
```

실물 제어에는 Pico H의 CircuitPython 11.0.1과 MDD3A 드라이버, SEN0291 센서를 사용했다. `boot.py`와 `code.py`는 Pico 프로그램이다. A와 B 폴더의 `pico-firmware.py`는 해당 단계에서 보관한 버전이다. PC의 `bench.py`, `measure_a.py`, `measure_b.py`, `measure_cde.py`는 실제 모터를 구동할 수 있다. 포트 COM6, 센서 주소 0x45와 엔코더 보정값 1,328.45계수/회전은 이 장치의 설정이다. 구동 전에 배선, 전류 제한, 축 고정과 전원 차단 수단을 확인해야 한다.
