# 3D 프린트 부품 (rig.py가 생성)

Bambu H2D, FDM. STL은 `out/stl/`에 **프린트 방향 그대로**(바닥면 Z = 0) 저장됩니다. 인서트는 황동 열압입(M2 ⌀3.2, M2.5 ⌀3.6, M3 ⌀4.0 구멍).

| 부품 | 재료 | 노즐 mm | 층 mm | 크기 (프린트 방향) mm | 메모 |
|---|---|---|---|---|---|
| `made_socket_block` | PLA | 0.4 | 0.1 | 60 × 60 × 10.5 | top face down; card datum = ironed top surface; 6 walls, 40 % gyroid; inserts: 2x M2, 6x M2.5, 4x M3; 2x d2 dowels pressed |
| `made_card_carrier` | PLA | 0.4 | 0.15 | 32 × 32 × 5.6 | flange on the bed; 2x M2.5 counterbored heads |
| `made_plate_1p5` | PLA | 0.4 | 0.1 | 44 × 44 × 1.5 | top face on smooth PEI; 15 layers; 4x M2.5 clearance |
| `made_stub` | PLA | 0.2 | 0.06 | 8 × 8 × 4.4 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `made_index_plate` | PLA | 0.4 | 0.15 | 60 × 60 × 12.0 | plate top on the bed, posts up |
| `made_spring_clamp` | PETG | 0.4 | 0.1 | 11 × 6 × 2.7 | flat; wire glued in the root groove |
| `made_tip_holder` | PLA | 0.4 | 0.1 | 16 × 16 × 12.0 | stylus end on the bed; M2 insert (stylus), M3 insert (arm clamp) |
| `made_head_adapter` | PLA | 0.4 | 0.15 | 6 × 20 × 13.1 | AS5311 adapter board on 2x M2 inserts |
| `made_rod_block` | PLA | 0.4 | 0.15 | 12 × 12 × 6.0 | M3 insert for the rod clamp screw |
| `made_carriage_bracket` | PLA | 0.4 | 0.15 | 34 × 30 × 16.0 | on its back face (layers along the load); 4x M3 inserts |
| `made_center_plug` | PLA | 0.4 | 0.08 | 18 × 18 × 6.5 | tip alignment by contact depth (DESIGN 5.2) |
| `coupons/coupon_plate_cut14p00` | PLA | 0.4 | 0.1 | 44 × 44 × 1.5 | top face on smooth PEI; 15 layers; 4x M2.5 clearance |
| `coupons/coupon_plate_cut14p05` | PLA | 0.4 | 0.1 | 44 × 44 × 1.5 | top face on smooth PEI; 15 layers; 4x M2.5 clearance |
| `coupons/coupon_plate_cut14p10` | PLA | 0.4 | 0.1 | 44 × 44 × 1.5 | top face on smooth PEI; 15 layers; 4x M2.5 clearance |
| `coupons/coupon_socket_onepiece` | PLA | 0.4 | 0.1 | 60 × 60 × 12.0 | plate + socket in one part |
| `coupons/coupon_stub_fit_m004` | PLA | 0.2 | 0.06 | 8 × 8 × 4.4 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `coupons/coupon_stub_fit_m002` | PLA | 0.2 | 0.06 | 8 × 8 × 4.4 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `coupons/coupon_stub_fit_p000` | PLA | 0.2 | 0.06 | 8 × 8 × 4.4 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `coupons/coupon_stub_fit_p002` | PLA | 0.2 | 0.06 | 8 × 8 × 4.4 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `coupons/coupon_stub_fit_p004` | PLA | 0.2 | 0.06 | 8 × 8 × 4.4 | top face on smooth PEI (ball contact); cross fit from the coupon set |
| `coupons/coupon_stub_fit_p006` | PLA | 0.2 | 0.06 | 8 × 8 × 4.4 | top face on smooth PEI (ball contact); cross fit from the coupon set |
