# itlubs-switch-bench

자석축(홀) 키보드 스위치 한 개를 고정해 놓고 **스트로크, 자성(시작/바닥, B–이동 곡선), 자기 분해능, 같은 모델 스위치 사이의 편차, 스템 흔들림, 키압 곡선**을 재는 벤치입니다. 측정 UI는 웹 페이지(Web Serial) 하나입니다.

설계 문서는 [DESIGN.md](DESIGN.md)입니다. 기구는 **프린트 프레임안**입니다(DESIGN 6.1, 6.6–6.9): 바닥, XY 슬라이드, Z 발·위 브리지·캐리지, 팁 팔, 엔코더 띠 기둥, 소켓을 오너의 Bambu H2D로 프린트하고(벤치 부품 약 0.5 kg, 약 20시간, `cad/out/print_table.md`), Z 운동은 8 mm 봉 + LM8UU + T8 리드 나사 + NEMA17로 만듭니다. 정확도를 정하는 AS5311(팁 쪽 위치), 로드셀, PCB는 그대로 삽니다. 1대 추정 **$607 → $347**(DESIGN 9.1). 이 저장소는 지연 측정 보드 저장소(itlubs-latency-bench)의 `hardware/switch-bench`에서 기록째로 옮겨 왔습니다(1단계, 그 저장소의 PR #28). 지연 보드와는 선 몇 가닥(TRIG, MARK, GND)으로만 선택 연결하며 코드는 공유하지 않습니다. 필요한 것은 복사해 옵니다.

```
DESIGN.md              설계 (원리, 부품, 정확도 예산, 비용)
sim/                   자석 시뮬레이션 (magpylib), sim/README.md
cad/                   3D 모델 (CadQuery), STL/STEP, 렌더
firmware/              메인 보드 펌웨어 뼈대 (PlatformIO, STM32G474), firmware/README.md
web/                   측정 페이지 뼈대 (Web Serial, 가상 장치), index.html을 브라우저로 엶
tech-debt-tracker.md   알려진 한계와 후속 작업
```

## 검사 (CI와 같음)

```sh
python3 -m venv .venv && .venv/bin/pip install magpylib numpy cadquery==2.8.0
(cd sim && ../.venv/bin/python magnet_sim.py --check)
(cd cad && ../.venv/bin/python rig.py --check)
make -C firmware/test                 # 펌웨어 호스트 시험
(cd firmware && pio run)              # STM32G474 빌드
node --test web/test/                 # 페이지 시험 (node 18 이상)
```

페이지는 빌드가 없습니다. `web/`을 로컬 서버로 열면 됩니다(예: `python3 -m http.server -d web`, Web Serial은 Chrome/Edge 데스크톱). 보드 없이도 '가상 장치'로 흐름을 볼 수 있습니다.

CI(`.github/workflows/ci.yml`)는 오너의 self-hosted 러너에서 돌고, 비밀값 검사(`secrets.yml`, gitleaks)는 모든 푸시에서 돕니다.
