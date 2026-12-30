# firmware/: 메인 보드 펌웨어 (STM32G474RET6)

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
| `src/safety.c` | 안전 규칙: 비상 정지, 리밋, 과부하 250 gf(FORCE 중에는 F_limit + 20 gf), DRDY 5 ms, 엔코더 경고·불일치 4 µm, 소프트 리밋, 원점 전 2 mm, 스텁 위 0.5 mm에서 1 mm/s, 추종 오차, 시간 제한, 하트비트, USB 분리(VBUS), 감시 지연(OVERDUE) | `test_safety` |
| `src/proto.c` | 줄 단위 명령 해석, 바이트 → 줄 조립(넘친 줄은 버림) | `test_proto` |
| `src/app.c` | 상태 기계: 원점 잡기, 접촉 영점, 누름 반복, 포스 커브(누르기·떼기, `C` 샘플), 올림, 정지점 평균, 고장 처리, 스트림 | `test_app`(가상 스테이지·스위치·로드셀) |
| `src/lcell.c` | ADS1220 폴링 순서 전체(`lcell_poll`: 캡처 → 전송 → 그 뒤 TIM2로 나이), 전송 실패·오버캡처 수. main.c는 레지스터·SPI 접근만 줌 | `test_lcell`(가짜 TIM2·SPI) |
| `src/tmc2209.c` | TMC2209 UART 쓰기 데이터그램과 CRC | `test_tmc` |
| `src/as5311.c` | AS5311 SSI 24비트 프레임 해석(위치, OCF/COF/LIN/MagINC/MagDEC, 짝수 패리티) | `test_drivers` |
| `src/tmag5273.c` | TMAG5273 ID 확인, 누름(Z, 4×)·정지(XYZ, 8×) 설정, 결과 읽기, 축별 시각 보정. 설정 쓰기가 하나라도 실패하거나 읽기가 3번 연속 실패하면 '설정 안 됨'(`mode = OFF`)이 되고, 전체 재설정이 성공할 때까지 결과를 쓰지 않음 | `test_drivers`(가짜 I²C 레지스터, 설정 쓰기마다 NACK 주입) |
| `src/card.c` | 카드 24LC02 배치(아래), CRC-8, 단계별 작업(`card_job_step`: 한 번에 전송 하나) 읽기, 페이지 쓰기 + ACK 폴링 + 다시 읽어 비교 | `test_drivers`(가짜 24LC02) |
| `src/vbus.c` | PA9 VBUS_SENSE 디바운스(붙음 3 ms, 떨어짐 2 ms) | `test_drivers` |
| `src/guard.c` | TIM7 인터럽트 안의 실시간 감시: PA9 분리와 메인 루프 지연(> `GUARD_LATE_MS` 4틱)이면 스텝을 멈추고 ~EN을 올림(아래) | `test_guard`(인터럽트가 I²C 전송 중간에도 오는 시간선 시뮬레이션) |
| `src/bus.c`, `include/bus.h` | I²C 전송 마감 시간(`i2c_budget_us`), 복구 시간, 연속 타임아웃 3번이면 500 ms 격리 | `test_guard` |
| `src/cbus.c` | 카드 버스 스케줄러: 틱마다 한 가지 제한된 일(U2 재설정, U2 결과 읽기, 카드 작업 한 전송) | `test_guard`(멈춘 버스 포함) |
| `src/main.c` | 클록(24 MHz HSE → 150 MHz), 타이머, ADC, ADS1220, SPI2 SSI, I²C3, TMC2209 설정, USB CDC(VBUS 게이트), IWDG | 빌드만 |

## 타이머와 시각

- **TIM2**: 32비트, 1 MHz. 모든 시각의 기준이고, CH1이 ADS1220 DRDY 하강을, CH4(PA3)가 TMAG5273 INT 펄스를 캡처합니다.
- **TIM3**: AS5311 A/B ×4. 1 kHz마다 32비트로 넓힙니다.
- **TIM6**: 50 kHz 스텝 틱(우선순위 1). `zaxis_tick()` → DIR, STEP 펄스.
- **TIM7**: 1 kHz 샘플 틱(우선순위 2). TIM2·TIM3 값을 같은 순간에 래치하고 U1 ADC 변환을 시작한 뒤 AS5311 SSI 24비트를 읽습니다(SPI2, 586 kHz, 약 45 µs, 레지스터 직접). 나머지(ADC 결과, SSI 해석, ADS1220·U2 읽기, `app_tick_1ms`, 카드 요청)는 메인 루프가 합니다.

## 명령 (호스트 → 보드, 한 줄에 하나, `\n`)

| 명령 | 뜻 | 답 |
|---|---|---|
| `HELLO` | 버전 | `HELLO switch-bench fw=0.1.0 proto=1` |
| `STATUS` | 상태 | `STATUS st=IDLE z=<nm> homed=0/1 fault=<이름> f=<mgf> hall=<code> stub=<nm> u2=0/1 lc=0/1 armed=0/1 lost=<줄> missed=<DRDY> zero=0/1 latched=<16진 비트> ssi=0/1 enc_warn=0/1 card=<sn 또는 상태> u2_err=<실패한 U2 전송 수>` (u2=1은 U2가 설정까지 끝나 결과를 쓸 수 있을 때만; stub은 zero=1일 때만; ssi = 지금 SSI 프레임이 유효, card = 읽은 카드 sn 또는 `absent`/`blank`/`bad_crc`/`bad_version`/`bus`) |
| `HOME` | 위 리밋으로 원점: 2 mm/s로 올라가 스위치 → 0.5 mm 내려옴 → 0.1 mm/s로 다시 → z = 0 → 0.3 mm 내려와 스위치를 놓음 | `OK HOME` … `DONE HOME` |
| `ZERO` | 스텁 높이를 무효로 하고, 1 mm/s로 min(z+5 mm, −0.3 mm)까지 올라가 100 ms 쉰 뒤 하중 없이 영점(tare). 첫 영점이 과부하 기준(tare0)이 되고, 다음 영점이 그와 20 gf 넘게 다르면 거절. 그 뒤 0.2 mm/s로 내려가 3 gf 접촉 = 스텁 높이, 0.5 mm 위로. 로드셀이 건강하지 않으면 거절 | `OK ZERO` … `DONE ZERO stub=<nm>` 또는 `ERR ZERO tare_shift f=<mgf>` / `no_contact` / `loadcell` |
| `PRESS v [fstop] [n]` | 지금 높이에서 v µm/s(1–1000)로 F_stop gf(기본 150, 10–240)까지 누르고 제자리로, n회(1–100, 기본 1). 범위는 받은 단위 그대로 검사 | `OK PRESS …` 뒤 끝 줄은 꼭 하나: `DONE PRESS n=<완료> lost=<버린 줄> missed=<놓친 DRDY>`, `ERR PRESS no_fstop n=… lost=… missed=…`(남은 횟수 취소, 위로 돌아간 뒤), `ERR PRESS stopped n=…`(STOP), 또는 `FAULT …` |
| `FORCE [v] [flimit] [step]` | 포스 커브(DESIGN 3.6.1). 허가는 PRESS와 같음(원점, 유효한 영점, 건강한 로드셀). 지금 높이(영점 접촉보다 0.3 mm 위 이상)에서 v µm/s(10–200, 기본 100)로 내려가 F_limit gf(20–200, 기본 100)에서 멈추고 같은 속도로 시작 높이까지 올라옴. 그동안 `C` 줄: 방향마다 첫 힘, 이동이 step µm(2–100, 기본 10) 격자의 다음 칸에 들어갈 때, 힘이 2 gf 바뀔 때. **FORCE 동안 과부하 한계 = F_limit + 20 gf**(넘으면 `FAULT OVERLOAD`, 걸림, 1 mm 물러남). 이 한계는 걸린 고장과 함께 남아 STOP 뒤의 `CLEAR`도 그 한계로, 그리고 과부하가 걸린 순간의 이득·영점으로 원시 코드에서 다시 계산한 힘으로 다시 보고(하중이 남으면 `ERR CLEAR OVERLOAD`; 나중의 재교정이 하중을 감출 수 없음), 성공한 CLEAR나 고장 없이 끝난 FORCE가 내림. 범위는 받은 단위 그대로 검사 | `OK FORCE v=<nm/s> flimit=<mgf> step=<nm> cap=<mgf>` 뒤 끝 줄은 꼭 하나: `DONE FORCE n=<C 줄> lost=<버린 줄> missed=<놓친 DRDY>`, `ERR FORCE no_limit n=…`(영점 아래 5 mm까지 F_limit 없음, 돌아온 뒤), `ERR FORCE stopped n=…`(STOP), 또는 `FAULT …`. 인자 오류: `ERR FORCE speed`/`flimit`/`step`/`start_too_low` |
| `RAISE um` | um만큼 위로(손이 들어갈 자리, ≤ 20 mm) | `OK RAISE` |
| `HOLD ms` | U2 Bx/By/Bz를 ms(50–5000) 동안 평균 | `HOLD n=<세트> bx=<nT> by=<nT> bz=<nT>` |
| `STOP` | 움직임만 멈춤: 감속 정지, 누름 반복 취소. 고장이면 드라이버를 끄고 물러나기도 즉시 멈춤. **고장을 지우지 않음** | `OK STOP` 또는 `OK STOP fault=<고장>` |
| `CLEAR` | 걸린(latched) 고장을 지움. 물러나는 중이면 거절. 걸린 고장마다 조건을 지금 다시 보고(무장과 무관), 비상 정지·리밋·엔코더·과부하가 지금 있으면 거절. 로드셀이 건강하지 않으면 과부하·로드셀 고장은 지우지 않음(하중이 없음을 보일 수 없음). UNHOMED·SOFTLIMIT은 원점을 무효로 하고 원점 전 2 mm 창을 지금 위치로 다시 잡음 | `OK CLEAR` 또는 `ERR CLEAR <고장>` / `ERR CLEAR retreat` |
| `HB` | 하트비트(답 없음). 움직이는 동안 1 s 넘게 아무 줄도 없으면 `FAULT HEARTBEAT` | |
| `CARD` | 카드를 다시 읽음(카드를 바꾼 뒤): U2를 다시 찾고 EEPROM을 읽음. 무장 중(물러나기 포함)이면 `ERR CARD busy st=…`, 카드 작업이 이미 있으면 `ERR CARD busy card` | `CARD sn=SB000042 u1=MT9102ET u2=0/1 u2_found=0/1 sens=<µV/mT> zero=<코드> gain=<ppm> die=<µm>` 또는 `CARD none status=<상태> u2_found=0/1` |
| `CARDSET serial u1 u2 sens zero gain die` | 카드 EEPROM 쓰기(`authorize()`: IDLE, 고장·무장·카드 작업 없음): serial 0–999999(sn = `SB` + 6자리), u1 1 = MT9102ET / 2 = MT9101ET, u2 0/1(U2 실장), sens 1–65535 µV/mT, zero 0–4095, gain 500000–2000000 ppm, die 0–5000 µm. 쓴 뒤 다시 읽어 비교 | `OK CARDSET` + `CARD …` 또는 `ERR CARDSET serial`/`u1`/`u2`/`u1_cal`/`u2_gain`/`die`(인자), `ERR CARDSET absent`/`bus`/`bad_crc`(쓰기), `ERR CARDSET cancelled fault`/`detached`(시작 전에 고장·분리) |
| `STREAM 0/1` | 쉬는 동안에도 샘플 줄을 보냄(누름·영점 중에는 늘 보냄) | `OK STREAM 1` |
| `LCAL ngf` | 로드셀 이득(ngf/코드, 공칭 466000). 힘 기준을 바꾸므로 `authorize()`를 거침: IDLE이고 걸린 고장·무장·카드 작업이 없을 때만(FORCE 중이나 과부하가 걸린 동안에는 `ERR LCAL busy st=…` / `fault=…`) | `OK LCAL …` |

잘못된 명령: `ERR <명령> bad_args`, 바쁠 때: `ERR <명령> busy st=<상태>`, 카드 작업 중: `ERR <명령> busy card`.

**카드 작업과 움직임은 겹치지 않습니다.** `CARD`/`CARDSET`이 받아들여지면 그 요청은 끝날 때까지(`CARD …`/`ERR CARDSET …` 줄) 벤치를 예약합니다: 움직이는 명령과 HOLD는 모두 `ERR <명령> busy card`. 시작 전에 고장이 걸리거나 USB가 빠지면 요청은 취소됩니다(`ERR CARD(SET) cancelled …`). main.c는 무장 중에는 카드 작업을 시작하지도 진행하지도 않습니다.

**허가(authorization)**: 움직이는 명령(HOME, ZERO, PRESS, FORCE, RAISE), 기준을 바꾸는 명령(ZERO = 영점, LCAL = 이득, CARDSET = 카드 교정값)과 HOLD는 모두 한 술어(`app.c authorize()`)를 거칩니다: IDLE이고 무장 안 됨, 걸린 고장 없음(`ERR <명령> fault=<고장>`), 그리고 명령마다 원점(`not_homed`), 유효한 영점(`not_zeroed`), 건강한 로드셀(`loadcell`). 상태는 둘뿐입니다.
- `latched`: 일어난 고장의 집합. STOP은 지우지 않고 CLEAR만 지웁니다(위). 비어 있지 않으면 FAULT.
- `zero_valid`: PRESS를 허가하는 영점. 성공한 ZERO만 켜고, 모든 고장, 로드셀 이상(DRDY 5 ms 침묵, SPI 실패, 레일: 쉬는 동안에도), HOME, 그리고 받아들여진 모든 ZERO 시작이 끕니다.

과부하는 첫 영점 뒤에는 무장 여부와 상관없이 늘 봅니다(쉬는 동안 누가 로드셀을 눌러도 FAULT). 영점·누름·포스 커브 중의 `LOADCELL`·`OVERLOAD`는 1 mm 물러납니다.

**안전한 복구**: 고장 줄을 보면 (1) 필요하면 `STOP`(물러나기 중단), (2) 원인을 없앰(비상 정지 복귀, 하중 제거, 로드셀 배선), (3) `CLEAR` — `ERR CLEAR <고장>`이면 원인이 아직 있습니다, (4) 영점이 무효이므로 `ZERO`(UNHOMED·SOFTLIMIT·ENCODER 뒤에는 `HOME`부터). 물러난 뒤에도 하중이 남으면 CLEAR가 거절되고 아무것도 움직일 수 없습니다: 손으로 원인을 없애거나 전원을 껐다 켭니다. 첫 영점(tare0)이 리셋 때까지 남으므로, 로드셀이 20 gf 넘게 흐르면 ZERO가 `tare_shift`로 거절되고 전원을 껐다 켜야 합니다.

**무장(armed)**: 드라이버 ~EN과 스텝은 명령이 움직임을 시작할 때만 켜지고(무장), IDLE로 돌아가거나 고장이면 꺼집니다. 무장할 때 프로파일과 폐루프 보정을 엔코더 값에 다시 맞추므로, 쉬는 동안의 드리프트나 손으로 옮긴 거리가 보정 스텝이 되지 않습니다. 쉬는 동안에는 로드셀 검사도 쉽니다(DRDY가 멈춰도 고장 아님). 로드셀 침묵·레일 검사는 접촉할 수 있는 상태(영점, 누름)에서 봅니다. 과부하 힘은 지금 영점과 첫 영점 기준 중 큰 쪽입니다.

## 보드 → 호스트

- `S <t_us> <z_nm> <hall>`: 1 kHz 샘플. 시각, 엔코더 위치(원점 기준), U1 코드.
- `F <t_us> <code> <mgf>`: ADS1220 결과. DRDY 캡처 시각과 함께.
- `M <t_us> <bx> <by> <bz>`: U2 정지 모드 결과(XYZ, 8×, 250 Hz), 벤치 축, nT. t는 **Z 변환 가운데** = INT − 100 µs. X는 그보다 400 µs, Y는 200 µs 앞입니다(DESIGN 3.3).
- `B <t_us> <bz>`: U2 누름 모드 결과(Z만, 4×, 1 kHz). 영점·누름 중에는 `M` 대신 이것만 나옵니다. t = INT − 50 µs. `HOLD`는 `M` 세트만 셉니다.
- `C <t_us> <d> <x_nm> <mgf>`: 포스 커브 샘플(`FORCE` 중). t = 힘의 DRDY 캡처 시각, d = 1 누르기 / −1 떼기, x = ZERO 접촉점(3 gf)에서의 이동(nm, 아래가 +; 그 틱의 엔코더), mgf = ZERO 영점 기준 힘.
- `FAULT <이름> z=<nm> f=<mgf>`: 고장. 드라이버가 꺼집니다. 영점·누름 중의 `LOADCELL`·`OVERLOAD`면 1 mm 물러납니다. 물러나는 동안에도 비상 정지, 리밋, 소프트 리밋, 추종 오차, 시간 제한, 하트비트를 봅니다.
- `RETREAT_DONE z=<nm>` / `RETREAT_ABORT <고장> z=<nm>`: 물러나기 끝 / 위 검사 중 하나로 중단(드라이버 꺼짐, 그 고장도 걸림).
- 샘플 줄(`S`, `F`, `M`, `B`, `C`)은 TX 링이 3/4 차면 먼저 버려집니다. 답과 고장 줄은 남은 1/4로 갑니다. 버린 줄 수는 `DONE PRESS lost=`, `DONE FORCE lost=`와 `STATUS lost=`에 나옵니다. `FORCE` 중에도 `S`/`F`/`B`가 PRESS처럼 나옵니다.

페이지가 `F`와 `M`/`B`의 시각으로 `S`의 위치를 보간합니다(DESIGN 7.3).

## USB 연결과 분리 (VBUS)

D+ 풀업(USB FS 내장)은 **PA9 VBUS_SENSE가 3 ms 연속 high일 때만** 켭니다(`USBD_Init` + `USBD_Start`). 부팅 때 USB를 시작하지 않으므로, 12 V만 들어온 보드가 꺼진 호스트의 D+를 거꾸로 먹이지 않습니다(USB 2.0 7.1.5). PA9가 2 ms 연속 low면 분리로 보고 `USBD_Stop`(풀업 끔) + `USBD_DeInit`, TX 링과 반쯤 받은 명령을 버립니다. 다시 꽂으면 처음부터 열거합니다.

PA9 디바운스는 메인 루프가 아니라 **TIM7 인터럽트**(`guard.c`)에서 합니다. 떨어짐이 확정되는 틱에 인터럽트가 바로 스텝을 멈추고(TIM6이 스텝을 내지 않음) ~EN을 올리며 D+ 풀업(DPPU)을 끕니다: PA9가 떨어진 뒤 **최대 `GUARD_DETACH_BOUND_US` = 2.02 ms**, 메인 루프가 I²C 전송 중이든 멈췄든 같습니다(`test_guard`가 SDA를 붙잡은 버스와 완전히 멈춘 메인 루프로 확인). USB 정지·해제는 그 뒤 메인 루프가 합니다. 같은 인터럽트가 메인 루프의 감시 틱도 셉니다: `GUARD_LATE_MS`(4) 틱 넘게 `app_tick_1ms`가 돌지 않으면 스텝을 멈추고, 앱은 다음 틱에 움직이던 중이면 `FAULT OVERDUE`로 갑니다. 메인 루프가 뒤처지면 밀린 틱을 다시 돌리지 않고 가장 새 틱만 돌립니다.

분리는 **하트비트 끊김과 같이** 다룹니다: 움직이는 동안(무장)이면 `FAULT VBUS`로 정지하고 고장이 걸리며 영점이 무효가 됩니다(물러나는 중이면 `RETREAT_ABORT VBUS`). 과부하와 분리가 같은 틱에 오면 `FAULT OVERLOAD` 뒤 물러나기를 시작하기 전에 그 조건들을 먼저 보고 `RETREAT_ABORT VBUS`로 끝납니다(한 틱도 움직이지 않음). 쉬는 동안의 분리는 아무것도 하지 않습니다. 다시 연결한 뒤 `STATUS`의 `fault=VBUS`를 보고 `CLEAR` → `ZERO`.

## 카드 EEPROM (24LC02, I²C 0x50) 배치 v1

40바이트, 주소 0부터, 8바이트 페이지 5개로 씁니다(각 ~5 ms, ACK 폴링). 정수는 리틀 엔디안.

| 주소 | 크기 | 내용 |
|---|---|---|
| 0 | 4 | `SBC1` |
| 4 | 1 | 배치 버전 1 |
| 5 | 8 | 일련번호(ASCII, 0 채움) |
| 13 | 8 | U1 품번(ASCII) |
| 21 | 1 | 플래그: b0 U2 실장, b1 U1이 밑면(`CARDSET`은 아직 0으로 씀) |
| 22 | 2 | U1 감도 µV/mT |
| 24 | 2 | U1 영점 코드 |
| 26 | 4 | U2 이득 ppm(부호 있음) |
| 30 | 2 | 유효 다이 높이 µm |
| 32–38 | 7 | 예약(0) |
| 39 | 1 | CRC-8(다항식 0x07, 0–38) |

모두 0xFF면 `blank`, 버전이 다르면 `bad_version`, CRC가 틀리면 `bad_crc`. 글자 필드의 공백·제어 문자는 `?`로 바꿉니다(key=value 줄이 깨지지 않게). 부팅할 때와 `CARD`마다 읽고(U2도 다시 찾음), 부팅 때의 `CARD` 줄은 호스트가 없어 버려지므로 페이지가 연결 직후 `CARD`를 보냅니다.

I²C3는 HSI16에서 **400 kHz**입니다(DESIGN 3.3은 1 MHz로 계산). 누름 모드의 Z 2바이트 읽기는 약 0.1 ms, XYZ 6바이트는 약 0.25 ms라 1 kHz / 250 Hz에 충분합니다.

**I²C는 늘 제한된 시간 안에 끝납니다.** HAL 전송 함수(BUSY 25 ms 대기)를 쓰지 않고 레지스터로 직접 하며, 전송마다 바이트 수로 정한 마감(`i2c_budget_us`, 예: XYZ 읽기 330 µs)을 TIM2로 봅니다. NACK이면 주변 장치가 STOP을 내고, 마감을 넘기면 주변 장치를 리셋하고 버스를 복구합니다(SCL 9펄스 + STOP, ≤ 150 µs). 연속 타임아웃 3번이면 버스를 500 ms 격리하고(그동안 전송 0), 그 뒤 한 번 시험합니다. 메인 루프는 틱마다 카드 버스 일을 **하나만** 합니다(`cbus.c`): U2 재설정(실패 뒤에는 100 ms마다), U2 결과 읽기, 또는 카드 작업의 전송 하나(무장 안 됐을 때만). 한 틱의 최악은 `CBUS_TICK_MAX_US`(1.41 ms)로 감시 지연 한계 4 ms 안입니다. 카드 쓰기는 이렇게 약 30틱에 걸쳐 진행되고 그동안 벤치는 예약됩니다.

## 아직 없는 것과 한계

- **소켓 NTC**(ADC2), **TRIG/MARK**(DESIGN 7.4, 후속 작업).
- U2가 없거나 응답하지 않으면 `u2=0`이고 `HOLD`는 `ERR HOLD no_u2`로 거절됩니다.
- TMC2209 응답 읽기와 진단(DIAG)이 없습니다.
- 스텝 틱이 메인 루프와 `app.z`를 나누므로, 앱을 돌리는 동안 스텝 틱을 가립니다(`main.c`). 그동안 틱 한두 개가 빠집니다.
- 실물에서 아직 돌려 보지 않았습니다(보드 제작 전). 처음 켤 때 볼 것:
  - AS5311 SSI 비트 정렬(앞의 더미 비트, CPOL/CPHA): 띠 위에서 `STATUS ssi=1`, 손으로 옮길 때 A/B와 SSI가 같은 거리를 내는지(불일치 4 µm면 `FAULT ENCODER`).
  - U2 축 부호(`board.h` `U2_BENCH_*`): 자석을 +X, +Y, +Z로 옮겨 `M` 부호 확인, `B` 1 kHz / `M` 250 Hz 간격과 INT 오버캡처 없음.
  - I²C 복구: SDA를 GND로 잠깐 붙잡아 `u2=0`, `u2_err` 증가, 놓은 뒤 500 ms 안에 U2 재설정과 `u2=1`. 그동안 누름이 끊기지 않고 `FAULT OVERDUE`가 없는지.
  - 카드: 빈 카드에서 `CARD none status=blank`, `CARDSET`으로 쓰고 `CARD`로 다시 읽기, 카드를 뺐을 때 `absent`.
  - VBUS: 12 V만 켠 채로 D+에 풀업이 없는지(1.5 kΩ 없음), 누르는 중 케이블을 뽑아 `FAULT VBUS`와 정지, 다시 꽂아 열거·`fault=VBUS`·`CLEAR`.
