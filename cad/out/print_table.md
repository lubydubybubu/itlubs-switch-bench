# 3D 프린트 부품 (rig.py가 생성)

Bambu H2D, FDM. STL은 `out/stl/`에 **프린트 방향 그대로**(바닥면 Z = 0) 저장됩니다. 인서트는 황동 열압입(M2 ⌀3.2, M2.5 ⌀3.6, M3 ⌀4.0 구멍). g과 시간은 STL 부피에서 낸 **추정**입니다(벽 × 선폭 0.42 mm는 꽉 차게, 나머지는 채움 비율, 평균 유량 8 mm³/s @ 0.4/0.2 mm를 층 높이와 재료로 줄임; 슬라이서 값 아님, ±40 %). 모든 부품이 서포트 없이 프린트되도록 방향을 정했습니다.

| 부품 | 재료 | 노즐 mm | 층 mm | 벽 | 채움 | 서포트 | 크기 (프린트 방향) mm | g | h | 메모 |
|---|---|---|---|---|---|---|---|---|---|---|
| `made_base` | PLA | 0.4 | 0.2 | 3 | 15 % | none | 160 × 260 × 46.0 | 193.8 | 5.5 | floor on the bed, ribs up; textured PEI ok; push-lug inserts are horizontal; brass inserts (from the fastener model): M3 ×16 |
| `made_xy_slide` | PLA | 0.4 | 0.15 | 5 | 40 % | none | 80 × 80 × 8.0 | 37.3 | 1.4 | socket seat (top face) on smooth PEI; pull-screw inserts are horizontal (slide edges); brass inserts (from the fastener model): M3 ×6 |
| `made_socket_block` | PLA | 0.4 | 0.1 | 6 | 40 % | none | 60 × 60 × 10.5 | 25.4 | 1.5 | top face down; card datum = ironed top surface; 40 % gyroid; 2x d2 dowels pressed; brass inserts (from the fastener model): M2 ×2, M2.5 ×6, M3 ×4 |
| `made_card_carrier` | PLA | 0.4 | 0.15 | 4 | 40 % | none (8 mm cable-groove bridge) | 32 × 32 × 5.6 | 3.8 | 0.2 | flange on the bed; 2x M2.5 counterbored heads |
| `made_plate_1p5` | PLA | 0.4 | 0.1 | 3 | 100 % | none | 44 × 44 × 1.5 | 3.2 | 0.2 | top face on smooth PEI; 15 layers; 4x M2.5 clearance |
| `made_stub` | PLA | 0.2 | 0.06 | 3 | 100 % | none | 8 × 8 × 4.4 | 0.2 | 0.1 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `made_index_plate` | PLA | 0.4 | 0.15 | 4 | 30 % | none | 60 × 60 × 12.0 | 9.1 | 0.4 | plate top on the bed, posts up |
| `made_spring_clamp` | PETG | 0.4 | 0.1 | 3 | 100 % | none | 11 × 6 × 2.7 | 0.2 | 0.1 | flat; wire glued in the root groove |
| `made_tip_arm` | PLA | 0.4 | 0.1 | 6 | 60 % | none | 56 × 21 × 16.0 | 9.9 | 0.6 | bottom (ball end) on the bed; position path: PLA, not PA-CF (moisture growth); M4 counterbores from below, brass tube pressed; brass inserts (from the fastener model): M2 ×2 |
| `made_strip_post` | PLA | 0.4 | 0.15 | 5 | 40 % | none | 95 × 40 × 23.5 | 19.5 | 0.8 | strip face on smooth PEI (flat strip seat); position path |
| `made_z_carriage` | PA-CF | 0.4 | 0.2 | 4 | 50 % | none | 72 × 50 × 56.0 | 111.0 | 5.6 | bottom on the bed (bushing bores vertical = round); dry the spool, hardened nozzle; PETG works too (DESIGN 6.6); T8 nut M3 pilots print d2.6 |
| `made_z_foot` | PETG | 0.4 | 0.2 | 4 | 40 % | none | 80 × 28 × 32.0 | 41.5 | 1.5 | base face on the bed; 608ZZ press fit; rod pinch M3 x 16 + nuts in drop-in slots |
| `made_z_top` | PETG | 0.4 | 0.2 | 4 | 40 % | none | 80 × 48 × 45.0 | 50.2 | 1.8 | bridge on the bed, motor posts up; PETG because the motor runs ~45 C; rod pinch M3 x 16 + nuts |
| `made_center_plug` | PLA | 0.4 | 0.08 | 4 | 100 % | none | 18 × 18 × 6.5 | 2.0 | 0.2 | tip alignment by contact depth (DESIGN 5.2) |
| `coupons/coupon_plate_cut14p00` | PLA | 0.4 | 0.1 | 3 | 100 % | none | 44 × 44 × 1.5 | 3.2 | 0.2 | top face on smooth PEI; 15 layers; 4x M2.5 clearance |
| `coupons/coupon_plate_cut14p05` | PLA | 0.4 | 0.1 | 3 | 100 % | none | 44 × 44 × 1.5 | 3.2 | 0.2 | top face on smooth PEI; 15 layers; 4x M2.5 clearance |
| `coupons/coupon_plate_cut14p10` | PLA | 0.4 | 0.1 | 3 | 100 % | none | 44 × 44 × 1.5 | 3.2 | 0.2 | top face on smooth PEI; 15 layers; 4x M2.5 clearance |
| `coupons/coupon_socket_onepiece` | PLA | 0.4 | 0.1 | 6 | 40 % | none | 60 × 60 × 12.0 | 27.2 | 1.6 | plate + socket in one part |
| `coupons/coupon_stub_fit_m004` | PLA | 0.2 | 0.06 | 3 | 100 % | none | 8 × 8 × 4.4 | 0.2 | 0.1 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `coupons/coupon_stub_fit_m002` | PLA | 0.2 | 0.06 | 3 | 100 % | none | 8 × 8 × 4.4 | 0.2 | 0.1 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `coupons/coupon_stub_fit_p000` | PLA | 0.2 | 0.06 | 3 | 100 % | none | 8 × 8 × 4.4 | 0.2 | 0.1 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `coupons/coupon_stub_fit_p002` | PLA | 0.2 | 0.06 | 3 | 100 % | none | 8 × 8 × 4.4 | 0.2 | 0.1 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `coupons/coupon_stub_fit_p004` | PLA | 0.2 | 0.06 | 3 | 100 % | none | 8 × 8 × 4.4 | 0.2 | 0.1 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `coupons/coupon_stub_fit_p006` | PLA | 0.2 | 0.06 | 3 | 100 % | none | 8 × 8 × 4.4 | 0.2 | 0.1 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| **벤치 부품 합계(쿠폰 제외)** | PA-CF 111 g, PETG 92 g, PLA 304 g |  |  |  |  |  |  | **507** | **19.8** |  |
| **쿠폰 합계** | PLA 38 g |  |  |  |  |  |  | **38** | **2.8** |  |
