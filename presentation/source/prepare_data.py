"""Extract display data from the completed experiment, without simulating new values."""
from pathlib import Path
import csv, json, hashlib, shutil

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'presentation'
ASSETS = OUT / 'assets'
ASSETS.mkdir(exist_ok=True)
EVIDENCE = OUT / 'evidence'
EVIDENCE.mkdir(exist_ok=True)

def read(name):
    with (ROOT / 'results' / name).open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

summary = read('steady_state.csv')
waves = read('pwm_waveform_samples.csv')
traces = read('time_series.csv')
verification = read('verification.csv')
conditions = json.loads((ROOT / 'results/experiment_conditions.json').read_text())
cases = []
for row in summary:
    d = int(row['duty_percent'])
    full = [r for r in traces if int(r['duty_percent']) == d]
    chosen = set(range(0, len(full), 8)) | {len(full)-1}
    chosen.add(max(range(len(full)), key=lambda i: float(full[i]['rpm'])))
    trace = [[float(full[i]['time_s']), float(full[i]['rpm'])] for i in sorted(chosen)]
    wave = [[float(r['relative_time_ms']), float(r['bridge_v'])] for r in waves
            if int(r['duty_percent']) == d and float(r['relative_time_ms']) <= 1.5000001]
    cases.append(dict(duty=d, rpm=float(row['steady_rpm']), meanV=float(row['bridge_mean_v_first_3ms']),
                      peak=float(row['peak_rpm']), peakTime=float(row['peak_time_s']),
                      trace=trace, wave=wave, internalDuty=(1+d/100)/2))
assert [round(c['rpm'],2) for c in cases] == [0,297.40,589.77,877.36,1160.40,1439.09]
manifest = {}
for name in ('steady_state.csv', 'verification.csv', 'experiment_conditions.json'):
    shutil.copy2(ROOT/'results'/name, EVIDENCE/name)
for name in ('time_series.csv','pwm_waveform_samples.csv','steady_window_samples.csv','steady_state.csv','verification.csv'):
    with (ROOT/'results'/name).open('rb') as f:
        manifest[name]=hashlib.file_digest(f,'sha256').hexdigest()
shutil.copy2(ROOT/'PWMExperiment.mo', EVIDENCE/'PWMExperiment.mo')
payload = dict(cases=cases, conditions=conditions, sourceHashes=manifest,
               traceNote='Original CSV samples selected at 2 ms plus peak and endpoint; no new simulation.',
               maxSteadyError=max(float(r['steady_abs_diff_vs_12p5us_rpm']) for r in verification if r['max_solver_step_us']=='25'))
(ASSETS/'data.js').write_text('window.EXPERIMENT = '+json.dumps(payload,ensure_ascii=False,separators=(',',':'))+';\n',encoding='utf-8')
print(f'Extracted {sum(len(c["trace"]) for c in cases)} time samples and {sum(len(c["wave"]) for c in cases)} voltage samples.')
