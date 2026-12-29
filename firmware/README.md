# firmware/: 메인 보드 펌웨어 (STM32G474RET6, 뼈대)

PlatformIO + STM32Cube HAL입니다. 하드웨어와 무관한 논리는 `src/`의 순수 C 모듈에 두고, `test/`에서 호스트로 시험합니다(ASan, UBSan). 설계 근거는 `DESIGN.md` 3.1(위치), 3.6(힘과 안전), 7.2(핀), 7.3(신호와 시각)에 있습니다.

```
pio run                 # 빌드 (~/.local/bin/pio)
pio run -t upload       # J-Link (SWD 헤더)
make -C test            # 호스트 시험
```

| 파일 | 내용 | 시험 |
|---|---|---|
| `include/board.h` | 핀 배치(DESIGN 7.2, `pcb/tools/gen_sch.py`와 같음), 리드·마이크로스텝·엔코더 상수, U2 축 변환, TMC2209 설정 | |
| `src/zaxis.c` | 사다리꼴 속도 프로파일(엔코더 좌표, nm), 50 kHz 스텝 틱, 1 kHz 엔코더 폐루프(적분 보정, 추종 오차) | `test_zaxis` |
| `src/safety.c` | 안전 규칙: 비상 정지, 리밋, 과부하 250 gf, DRDY 5 ms, 엔코더 경고·불일치 4 µm, 소프트 리밋, 원점 전 2 mm, 스텁 위 0.5 mm에서 1 mm/s, 추종 오차, 시간 제한, 하트비트 | `test_safety` |
| `src/proto.c` | 줄 단위 명령 해석, 바이트 → 줄 조립(넘친 줄은 버림) | `test_proto` |
| `src/app.c` | 상태 기계: 원점 잡기, 접촉 영점, 누름 반복, 올림, 정지점 평균, 고장 처리, 스트림 | `test_app`(가상 스테이지·스위치·로드셀) |
| `src/lcell.c` | ADS1220 폴링 순서 전체(`lcell_poll`: 캡처 → 전송 → 그 뒤 TIM2로 나이), 전송 실패·오버캡처 수. main.c는 레지스터·SPI 접근만 줌 | `test_lcell`(가짜 TIM2·SPI) |
| `src/tmc2209.c` | TMC2209 UART 쓰기 데이터그램과 CRC | `test_tmc` |
| `src/main.c` | 클록(24 MHz HSE → 150 MHz), 타이머, ADC, ADS1220, TMC2209 설정, USB CDC, IWDG | 빌드만 |

## 타이머와 시각

- **TIM2**: 32비트, 1 MHz. 모든 시각의 기준이고, CH1이 ADS1220 DRDY 하강을 캡처합니다.
- **TIM3**: AS5311 A/B ×4. 1 kHz마다 32비트로 넓힙니다.
- **TIM6**: 50 kHz 스텝 틱(우선순위 1). `zaxis_tick()` → DIR, STEP 펄스.
- **TIM7**: 1 kHz 샘플 틱(우선순위 2). TIM2·TIM3 값을 같은 순간에 래치하고 U1 ADC 변환을 시작합니다. 나머지(ADC 결과, ADS1220 읽기, `app_tick_1ms`)는 메인 루프가 합니다.

## 명령 (호스트 → 보드, 한 줄에 하나, `\n`)

| 명령 | 뜻 | 답 |
|---|---|---|
| `HELLO` | 버전 | `HELLO switch-bench fw=0.1.0 proto=1` |
| `STATUS` | 상태 | `STATUS st=IDLE z=<nm> homed=0/1 fault=<이름> f=<mgf> hall=<code> stub=<nm> u2=0/1 lc=0/1 armed=0/1 lost=<줄> missed=<DRDY> zero=0/1 latched=<16진 비트>` (stub은 zero=1일 때만) |
| `HOME` | 위 리밋으로 원점: 2 mm/s로 올라가 스위치 → 0.5 mm 내려옴 → 0.1 mm/s로 다시 → z = 0 → 0.3 mm 내려와 스위치를 놓음 | `OK HOME` … `DONE HOME` |
| `ZERO` | 스텁 높이를 무효로 하고, 1 mm/s로 min(z+5 mm, −0.3 mm)까지 올라가 100 ms 쉰 뒤 하중 없이 영점(tare). 첫 영점이 과부하 기준(tare0)이 되고, 다음 영점이 그와 20 gf 넘게 다르면 거절. 그 뒤 0.2 mm/s로 내려가 3 gf 접촉 = 스텁 높이, 0.5 mm 위로. 로드셀이 건강하지 않으면 거절 | `OK ZERO` … `DONE ZERO stub=<nm>` 또는 `ERR ZERO tare_shift f=<mgf>` / `no_contact` / `loadcell` |
| `PRESS v [fstop] [n]` | 지금 높이에서 v µm/s(1–1000)로 F_stop gf(기본 150, 10–240)까지 누르고 제자리로, n회(1–100, 기본 1). 범위는 받은 단위 그대로 검사 | `OK PRESS …` 뒤 끝 줄은 꼭 하나: `DONE PRESS n=<완료> lost=<버린 줄> missed=<놓친 DRDY>`, `ERR PRESS no_fstop n=… lost=… missed=…`(남은 횟수 취소, 위로 돌아간 뒤), `ERR PRESS stopped n=…`(STOP), 또는 `FAULT …` |
| `RAISE um` | um만큼 위로(손이 들어갈 자리, ≤ 20 mm) | `OK RAISE` |
| `HOLD ms` | U2 Bx/By/Bz를 ms(50–5000) 동안 평균 | `HOLD n=<세트> bx=<nT> by=<nT> bz=<nT>` |
| `STOP` | 움직임만 멈춤: 감속 정지, 누름 반복 취소. 고장이면 드라이버를 끄고 물러나기도 즉시 멈춤. **고장을 지우지 않음** | `OK STOP` 또는 `OK STOP fault=<고장>` |
| `CLEAR` | 걸린(latched) 고장을 지움. 물러나는 중이면 거절. 걸린 고장마다 조건을 지금 다시 보고(무장과 무관), 비상 정지·리밋·엔코더·과부하가 지금 있으면 거절. 로드셀이 건강하지 않으면 과부하·로드셀 고장은 지우지 않음(하중이 없음을 보일 수 없음). UNHOMED·SOFTLIMIT은 원점을 무효로 하고 원점 전 2 mm 창을 지금 위치로 다시 잡음 | `OK CLEAR` 또는 `ERR CLEAR <고장>` / `ERR CLEAR retreat` |
| `HB` | 하트비트(답 없음). 움직이는 동안 1 s 넘게 아무 줄도 없으면 `FAULT HEARTBEAT` | |
| `CARD` | 카드 EEPROM 정보 | `CARD sn=… u1=… u2=0/1` 또는 `CARD none` |
| `STREAM 0/1` | 쉬는 동안에도 샘플 줄을 보냄(누름·영점 중에는 늘 보냄) | `OK STREAM 1` |
| `LCAL ngf` | 로드셀 이득(ngf/코드, 공칭 466000) | `OK LCAL …` |

잘못된 명령: `ERR <명령> bad_args`, 바쁠 때: `ERR <명령> busy st=<상태>`.

**허가(authorization)**: 움직이는 명령(HOME, ZERO, PRESS, RAISE)과 HOLD는 모두 한 술어(`app.c authorize()`)를 거칩니다: IDLE이고 무장 안 됨, 걸린 고장 없음(`ERR <명령> fault=<고장>`), 그리고 명령마다 원점(`not_homed`), 유효한 영점(`not_zeroed`), 건강한 로드셀(`loadcell`). 상태는 둘뿐입니다.
- `latched`: 일어난 고장의 집합. STOP은 지우지 않고 CLEAR만 지웁니다(위). 비어 있지 않으면 FAULT.
- `zero_valid`: PRESS를 허가하는 영점. 성공한 ZERO만 켜고, 모든 고장, 로드셀 이상(DRDY 5 ms 침묵, SPI 실패, 레일: 쉬는 동안에도), HOME, 그리고 받아들여진 모든 ZERO 시작이 끕니다.

과부하는 첫 영점 뒤에는 무장 여부와 상관없이 늘 봅니다(쉬는 동안 누가 로드셀을 눌러도 FAULT). 영점·누름 중의 `LOADCELL`·`OVERLOAD`는 1 mm 물러납니다.

**안전한 복구**: 고장 줄을 보면 (1) 필요하면 `STOP`(물러나기 중단), (2) 원인을 없앰(비상 정지 복귀, 하중 제거, 로드셀 배선), (3) `CLEAR` — `ERR CLEAR <고장>`이면 원인이 아직 있습니다, (4) 영점이 무효이므로 `ZERO`(UNHOMED·SOFTLIMIT·ENCODER 뒤에는 `HOME`부터). 물러난 뒤에도 하중이 남으면 CLEAR가 거절되고 아무것도 움직일 수 없습니다: 손으로 원인을 없애거나 전원을 껐다 켭니다. 첫 영점(tare0)이 리셋 때까지 남으므로, 로드셀이 20 gf 넘게 흐르면 ZERO가 `tare_shift`로 거절되고 전원을 껐다 켜야 합니다.

**무장(armed)**: 드라이버 ~EN과 스텝은 명령이 움직임을 시작할 때만 켜지고(무장), IDLE로 돌아가거나 고장이면 꺼집니다. 무장할 때 프로파일과 폐루프 보정을 엔코더 값에 다시 맞추므로, 쉬는 동안의 드리프트나 손으로 옮긴 거리가 보정 스텝이 되지 않습니다. 쉬는 동안에는 로드셀 검사도 쉽니다(DRDY가 멈춰도 고장 아님). 로드셀 침묵·레일 검사는 접촉할 수 있는 상태(영점, 누름)에서 봅니다. 과부하 힘은 지금 영점과 첫 영점 기준 중 큰 쪽입니다.

## 보드 → 호스트

- `S <t_us> <z_nm> <hall>`: 1 kHz 샘플. 시각, 엔코더 위치(원점 기준), U1 코드.
- `F <t_us> <code> <mgf>`: ADS1220 결과. DRDY 캡처 시각과 함께.
- `M <t_us> <bx> <by> <bz>`: U2 결과. INT 캡처 시각과 함께, 벤치 축, nT.
- `FAULT <이름> z=<nm> f=<mgf>`: 고장. 드라이버가 꺼집니다. 영점·누름 중의 `LOADCELL`·`OVERLOAD`면 1 mm 물러납니다. 물러나는 동안에도 비상 정지, 리밋, 소프트 리밋, 추종 오차, 시간 제한, 하트비트를 봅니다.
- `RETREAT_DONE z=<nm>` / `RETREAT_ABORT <고장> z=<nm>`: 물러나기 끝 / 위 검사 중 하나로 중단(드라이버 꺼짐, 그 고장도 걸림).
- 샘플 줄(`S`, `F`, `M`)은 TX 링이 3/4 차면 먼저 버려집니다. 답과 고장 줄은 남은 1/4로 갑니다. 버린 줄 수는 `DONE PRESS lost=`와 `STATUS lost=`에 나옵니다.

페이지가 `F`와 `M`의 시각으로 `S`의 위치를 보간합니다(DESIGN 7.3).

## 뼈대에 아직 없는 것

`sensors_t`에서 아래 값은 '없음'으로 보고되고, 그에 기대는 명령은 거절됩니다(`ERR HOLD no_u2` 등).

- **AS5311 SSI**(SPI2): 극 안 절대 위치와 자기장 경고. 없으면 A/B–SSI 불일치 검사도 쉽니다.
- **TMAG5273**(I²C3, INT → TIM2_CH4): `HOLD`와 `M` 줄. 설정은 DESIGN 3.3을 따릅니다(누름은 Z, 정지점은 XYZ 8×).
- **카드 EEPROM**(`CARD`), **소켓 NTC**(ADC2).
- **TRIG/MARK**(DESIGN 7.4, 후속 작업).

그 밖의 한계:
- TMC2209 응답 읽기와 진단(DIAG)이 없습니다.
- 스텝 틱이 메인 루프와 `app.z`를 나누므로, 앱을 돌리는 동안 스텝 틱을 가립니다(`main.c`). 그동안 틱 한두 개가 빠집니다.
- 실물에서 아직 돌려 보지 않았습니다(보드 제작 전).
