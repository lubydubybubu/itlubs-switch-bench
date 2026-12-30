# 나사 목록 (rig.py가 생성, 모델과 검사에 쓰는 그대로)

모든 나사는 머리·와셔·나사부·너트까지 모델링되어 자세별 겹침 검사에 들어가고, 물림 길이·인서트/탭 구멍과 둘레 재료·머리 자리·육각 렌치 경로를 `rig.py --check`가 봅니다. 물림 최소: 인서트 1d(M2는 2 mm), 탭(강철/알루미늄) 1d, 로드셀(알루미늄) 1.5d, 플라스틱 직결 2d, 너트는 너트 높이 전부.

| 나사 | 수 | 위치 | 머리 자리 | 와셔 | 물리는 곳 | 물림 mm (최소) |
|---|---|---|---|---|---|---|
| M2.5 x 6 | 2 | carrier_m25 | `made_card_carrier` | – | 황동 인서트 M2.5 in `made_socket_block` | 4.0 (2.5) |
| M2 x 4 | 2 | card_m2 | `made_sensor_card` | – | 황동 인서트 M2 in `made_socket_block` | 2.8 (2.0) |
| M2.5 x 6 | 4 | plate_m25 | `made_plate_1p5` | – | 황동 인서트 M2.5 in `made_socket_block` | 4.0 (2.5) |
| M3 x 12 | 4 | socket_m3 | `made_socket_block` | – | 황동 인서트 M3 in `made_xy_slide` | 4.7 (3.0) |
| M3 x 16 | 4 | slide_clamp | `made_xy_slide` | 9 × 0.8 | 황동 인서트 M3 in `made_base` | 5.7 (3.0) |
| M3 x 8 | 2 | xy_push | (밀기 나사, 자리 없음) | – | 황동 인서트 M3 in `made_base` | 5.7 (3.0) |
| M3 x 12 | 2 | xy_pull | `made_base` | 9 × 0.8 | 황동 인서트 M3 in `made_xy_slide` | 3.2 (3.0) |
| M3 x 16 | 4 | index_m3 | `made_index_plate` | – | 황동 인서트 M3 in `made_socket_block` | 4.0 (3.0) |
| M3 x 16 | 4 | foot_m3 | `made_z_foot` | – | 황동 인서트 M3 in `made_base` | 4.0 (3.0) |
| M3 x 16 | 2 | pinch_foot | `made_z_foot` | – | M3 너트(위에서 넣는 홈) | 2.4 (2.4) |
| M3 x 16 | 2 | pinch_top | `made_z_top` | – | M3 너트(위에서 넣는 홈) | 2.4 (2.4) |
| M3 x 35 | 4 | motor_m3 | `made_z_top` | – | 탭 in `buy_motor_nema17` | 4.0 (3.0) |
| M3 x 10 | 4 | nut_t8 | `buy_t8_nut` | – | 직결(파일럿) in `made_z_carriage` | 6.5 (6.0) |
| M4 x 14 | 2 | lc_fixed | `made_z_carriage` | – | 탭 in `buy_loadcell_500g` | 6.0 (6.0) |
| M4 x 14 | 2 | lc_free | `made_tip_arm` | – | 탭 in `buy_loadcell_500g` | 6.0 (6.0) |
| M2 x 5 | 2 | as5311_m2 | `buy_as5311_head` | – | 황동 인서트 M2 in `made_tip_arm` | 3.0 (2.0) |
| M3 x 12 | 2 | post_m3 | `made_strip_post` | 7 × 0.5 | 황동 인서트 M3 in `made_base` | 5.5 (3.0) |
| M3 x 6 | 4 | board_m3 | `made_main_board` | – | 황동 인서트 M3 in `made_base` | 4.4 (3.0) |

합계: M2 x 4 ×2, M2 x 5 ×2, M2.5 x 6 ×6, M3 x 10 ×4, M3 x 12 ×8, M3 x 16 ×16, M3 x 35 ×4, M3 x 6 ×4, M3 x 8 ×2, M4 x 14 ×4; M3 너트 ×4, M3 펜더 와셔 ×6, M3 와셔 ×2
