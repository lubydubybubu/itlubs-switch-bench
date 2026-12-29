"""Shared dimensions for the switch bench CAD (mm), phase 2. Keep in step with DESIGN.md and sim/.

Frame: origin = switch centre on the plate top surface, X right, Y back (away from
the user), Z up. Positions are the "home" pose (pusher at home, 1.4 mm above the stub, stem at
rest). rig.py moves the pusher chain, the stem group and the wobble spring for the other poses.

Target switch: Gateron KS-20 based magnetic switches on the KS-20 keyboard footprint (DESIGN 3.0).
Values marked (KS-20 drawing) come from Gateron's public product drawing; values marked
(assumed) are placeholders to be measured on a real switch.
"""

# --- KS-20 mounting (DESIGN 3.0, 6.2) -----------------------------------------------------
PLATE_T = 1.5            # plate thickness, top at Z = 0 (KS-20 drawing: 1.50 +0.01/-0.05)
PLATE_CUTOUT = 14.0      # square switch cutout (KS-20 drawing: 14.00 +0.05/-0.02)
PLATE_SIZE = 44.0
PCB_TOP_Z = -5.0         # sensor card top = 5.0 mm below plate top (KS-20 drawing: housing bottom 5.00)
CARD_T = 1.2             # = Gateron's flux test PCB thickness; U2 depth depends on it
CARD_SIZE = 22.0
PEG_X = 5.08             # KS-20 plastic locating pegs at (+-5.08, 0) (KS-20 drawing: 10.16 apart)
PEG_D = 1.7              # peg hole in a keyboard PCB (KS-20 drawing: d1.70 +-0.05)
PEG_HOLE_CARD = 1.9      # clearance on the card: the plate locates the switch, the card must not fight it
PEG_LEN = 2.7            # peg length below the housing bottom (KS-20 drawing: 2.70 +-0.1)
SOCKET_SIZE = 60.0       # socket block footprint (= XY stage top); plate 44 sits in the middle
SWITCH_POCKET = 16.0     # opening above the card; the 3 mm ring around it is the card datum
CARRIER_FLANGE = 32.0    # card carrier (inserted from below), flange in a counterbore
CARRIER_FLANGE_T = 4.5  # M2.5 socket heads sit in 2.8 mm counterbores from below (1.7 mm PLA left under each head)
CARRIER_SCREWS = ((13.5, 13.5), (-13.5, -13.5))   # 2x M2.5 x 6 from below into brass inserts in the block (DESIGN 6.2)
CARD_SCREWS = ((9.5, 9.5), (-9.5, -9.5))    # M2 from below through the card into brass inserts in the ring
CARD_DOWELS = ((-9.5, 9.5), (9.5, -9.5))    # d2 steel-free (brass / ceramic) pins pressed into the ring
STAGE_SCREWS = ((25.0, 0.0), (-25.0, 0.0), (0.0, 25.0), (0.0, -25.0))   # M3 from the top into the XY stage

# --- Hall sensors on the card (DESIGN 3.3, sim/magnet_sim.py) -------------------------------
U1_PKG = (2.9, 1.3, 1.1)             # SOT-23 linear Hall (MT9102ET), card TOP, at the switch centre
U2_PKG = (2.9, 1.6, 1.1)             # SOT-23-6 TMAG5273 (optional), card BOTTOM, coaxial with U1
DIE_ABOVE_PCB = 0.55                 # Hall element height in the package (assumed, = sim)
SENSOR_DIE_Z = PCB_TOP_Z + DIE_ABOVE_PCB                     # U1 die, -4.45
U2_DIE_Z = PCB_TOP_Z - CARD_T - DIE_ABOVE_PCB                # U2 die, -6.75

# --- switch and magnet (sim fit to the KS-20 spec flux; results/results.json "fit") ---------
TRAVEL = 3.5                         # KS-20 drawing: total travel 3.5 +-0.2
MAGNET_D = 4.0                       # assumed shape (sim: D4 x 2, Br fitted)
MAGNET_H = 2.0
GAP_BOTTOM = 2.74                    # magnet bottom -> U1 die at bottom-out (sim fit, checked by rig.py --check)
MAGNET_BOTTOM_REST_Z = SENSOR_DIE_Z + GAP_BOTTOM + TRAVEL   # = +1.79
HOUSING_TOP_Z = 6.0                  # upper housing top above plate (assumed)
HOUSING_BOTTOM_Z = PCB_TOP_Z         # bottom housing sits on the card top like on a keyboard PCB
HOUSING_RECESS = (6.0, 1.6)          # pocket in the housing floor over the top-side sensor (assumed: d, depth)
STEM_TOP_REST_Z = 13.6               # cross top at rest (assumed, MX-like)
CROSS = (4.1, 1.3, 3.6)              # arm length, arm width, cross height

# --- stub (FDM, 0.2 mm nozzle; JLC3DP resin only as fallback) -------------------------------
STUB_D = 8.0                         # straight outer wall = side-force contact surface
STUB_SLOT_DEPTH = 3.2                # how far the cross goes into the stub
STUB_TOP_WALL = 1.2                  # solid flat top above the cross (ball contact)
STUB_BOTTOM_Z = STEM_TOP_REST_Z - STUB_SLOT_DEPTH          # 10.4
STUB_TOP_Z = STEM_TOP_REST_Z + STUB_TOP_WALL               # 14.8
CROSS_FIT = 0.0                      # per-side clearance on the cross slot; set from the coupon test
COUPON_FITS = (-0.04, -0.02, 0.0, 0.02, 0.04, 0.06)        # FDM needs a wider bracket than resin

# --- pusher chain ---------------------------------------------------------------------------
BALL_D = 2.0
HOME_CLEAR = 1.4                     # ball bottom above stub top at home
BALL_BOTTOM_Z = STUB_TOP_Z + HOME_CLEAR
STYLUS_L = 10.0
HOLDER = (16.0, 16.0, 12.0)
LOADCELL = (12.0, 50.0, 8.0)         # x, y, z bar load cell 500 g (placeholder)
ROD_D = 8.0
ROD_Y = 26.0
ENC_ARM_X = 48.0                     # AS5311 head sits >= 40 mm from the switch (DESIGN 3.1)
ENC_GAP = 0.3
Z_RETRACT_WOBBLE = 10.0              # pusher raised for the wobble points (hand access to the clamp)

# --- frame ----------------------------------------------------------------------------------
BASE = (-160.0, 190.0, -100.0, 110.0, 8.0)   # x0, x1, y0, y1, thickness (bought 8 mm aluminium plate)
BASE_TOP_Z = -40.0
XY_MICRO = (60.0, 60.0, 28.0)        # manual XY micrometer stage under the socket
SOCKET_BLOCK_TOP_Z = -PLATE_T
COLUMN_Y = (65.0, 85.0)              # 2040 column, 40 along X
COLUMN_TOP_Z = 300.0
STAGE_Z = (130.0, 250.0)
MOTOR_NEMA11 = (28.0, 28.0, 32.0)
MAIN_BOARD = (100.0, 80.0)           # pcb/main-board outline (x, y)

# --- wobble: manual angle index + one calibrated non-magnetic spring (DESIGN 5) ---------------
INDEX_Z = (7.5, 10.5)                # index plate (printed) on 4 posts from the socket block
INDEX_ID = 32.0
INDEX_STEP_DEG = 30.0
INDEX_POSTS = ((26.0, 26.0), (-26.0, 26.0), (26.0, -26.0), (-26.0, -26.0))
SPRING_D = 0.5                       # phosphor-bronze wire, horizontal cantilever along the tangent
SPRING_L = 25.0
SPRING_Z = 12.5                      # contact height on the stub wall (stub spans 10.4-14.8 at rest)
SPRING_PRELOAD = 1.5                 # free tip sits 1.5 mm inside the wall -> F = k (1.5 - d)
TIP_BALL_D = 1.0                     # ruby ball glued on the wire end (straight-wall contact)
CLAMP_TOP_Z = 13.2

# --- 3D printing (Bambu H2D, FDM; DESIGN 6.4) ---------------------------------------------------
PRINT_BED = (300.0, 300.0, 300.0)    # conservative usable volume (one nozzle)
INSERT_M3 = 4.0                      # heat-set brass insert holes (M3: d4.0 x 5.7, M2.5: d3.6, M2: d3.2)
INSERT_M25 = 3.6
INSERT_M2 = 3.2
# fasteners (modeled as head + shank so the interference check sees them; ISO 4762 socket heads)
SCREW_M2 = (2.0, 3.8, 2.0)            # (shank d, head d, head h)
SCREW_M25 = (2.5, 4.5, 2.5)
SCREW_M3 = (3.0, 5.5, 3.0)
HEAD_RECESS_M25 = (5.0, 2.8)          # counterbore (d, depth) for the carrier screw heads
HOLE_COMP = 0.10                     # FDM hole compensation applied to the plate cutout coupons (+ per side / 2)
PLATE_COUPON_CUTOUTS = (14.00, 14.05, 14.10)   # printed plate coupons (FDM holes come out small)
