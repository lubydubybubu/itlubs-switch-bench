# 자석축 스위치 자석 시뮬레이션 (magpylib)

스위치 벤치 설계(`../DESIGN.md` 4장)의 숫자를 만드는 스크립트입니다. 자석 치수, 등급, 센서까지의 거리는 모두 **가정값**이고, 벤치가 실제 값을 잽니다.

```
sim/
  magnet_sim.py        모델 + 결과 생성 (results/summary.md, results.json, *.png)
  results/summary.md   표 (변형별 시작/바닥 자성, ΔBz/0.1 mm, 1D ADC 카운트(공급 전압·영점·극성·포화), 흔들림 감도,
                       회전 항을 넣은 기울기 역산과 공분산, TMAG 축별 잡음 예산, 1 % 목표의 높이·잔차 허용값, 주변 자성)
  results/*.png        b_vs_travel, dbz_per_0p1mm, wobble_bx
```

```sh
python3 -m pip install magpylib numpy matplotlib
python3 magnet_sim.py           # results/ 갱신
python3 magnet_sim.py --check   # CI: 축 위 해석식과 magpylib 비교(0.1 % 이내), 결과 범위 검사, 기울기 역산의 합성 참값 복원,
                                #     회전 항 누락 시 가짜 이동 크기, 1D 포화, TMAG 설정의 변환 시간, 그림 없음
```

CI(`.github/workflows/ci.yml`의 `switch-bench-sim` 잡)는 `--check`만 돌립니다(magpylib + numpy, 수 초).
