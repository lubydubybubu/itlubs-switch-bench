# 자석축 스위치 자석 시뮬레이션 (magpylib, 2단계: KS-20)

스위치 벤치 설계(`../DESIGN.md` 3.0, 3.3, 4장)의 숫자를 만드는 스크립트입니다. 자석은 원기둥(축 방향 자화, N극 아래)으로 두고, 모양(⌀4 × 2 mm)은 **가정값**, 세기(Br)와 바닥 간격은 **Gateron KS-20 공개 사양**(이동 3.5 mm, 센서 자리에서 시작 12 mT, 바닥 70 mT)에 맞춥니다. 실제 값은 벤치가 잽니다.

```
sim/
  magnet_sim.py        모델 + 결과 생성 (results/summary.md, results.json, *.png)
  results/summary.md   표: KS-20 맞춤과 사양 모서리, U1(MT9102ET 등) ADC 코드·mV·카운트/0.1 mm와 포화,
                       U2(TMAG5273) 범위와 잡음 예산(자리 표시 값), U2 Bx/By 자기 흔들림, 높이 허용값, 주변 자성
  results/results.json CAD 검사(cad/rig.py --check)가 맞춤 간격과 U2 깊이를 읽음
  results/*.png        b_vs_travel, u1_codes, dbz_per_0p1mm, wobble_bx
```

센서 자리: U1 = 카드 윗면, 스위치 중심(KS-20 키보드 자리), U2 = 카드(1.2 mm) 밑면, 같은 축. 다이 높이는 패키지 바닥에서 0.55 mm(가정).

```sh
python3 -m pip install magpylib numpy matplotlib
python3 magnet_sim.py           # results/ 갱신 (cad/의 GAP_BOTTOM이 맞춤 값과 0.01 mm 안인지 rig.py --check가 봄)
python3 magnet_sim.py --check   # CI: 축 위 해석식과 magpylib 비교(0.1 % 이내), KS-20 사양 재현, Br 타당성,
                                #     U1 기본 센서가 사양 모서리에서 포화 없음, U2 A1 ±40 mT 여유, U2 설정 변환 시간,
                                #     높이 허용값 범위, 흔들림 신호 > 3σ, 그림 없음
```

CI(`.github/workflows/ci.yml`의 `sim` 잡)는 `--check`만 돌립니다(magpylib + numpy, 수 초).
