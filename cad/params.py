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
BALL_D = 2.0                         # ZrO2 (or Si3N4) G10 bearing ball, glued on a brass tube (was a ruby CMM stylus)
HOME_CLEAR = 1.4                     # ball bottom above stub top at home
BALL_BOTTOM_Z = STUB_TOP_Z + HOME_CLEAR
STYLUS_L = 10.0                      # ball centre -> tip arm datum (holder_z0); the tube is pressed into the arm
STYLUS_TUBE = (3.0, 1.8)             # brass tube OD / ID: the ball sits on the ID edge
HOLDER = (16.0, 21.0, 12.0)          # tip block of the printed tip arm (above holder_z0); 21 wide for the M4 counterbores
TIP_ARM_DROP = 4.0                   # the whole tip arm (block, rib, head plate) starts 4 mm below holder_z0
LOADCELL = (12.0, 55.0, 8.0)         # x, y, z bar load cell 500 g (placeholder; measure the real cell)
LOADCELL_Y0 = -11.0                  # free end under the tip, fixed end under the carriage
LOADCELL_WINDOW = (10.0, 22.0)       # parallelogram window (y)
LC_FREE_HOLES = (-6.0, 6.0)          # 2x M4 tapped, free end: tip arm screws from below (ball tube between them)
LC_FIXED_HOLES = (30.0, 40.0)        # 2x M4 tapped, fixed end: carriage screws from the top
ENC_ARM_X = 48.0                     # AS5311 head sits >= 40 mm from the switch (DESIGN 3.1)
ENC_GAP = 0.3
STRIP_Z = (-15.0, 25.0)              # AS5311 strip span relative to holder_z0 (head chip: -1 .. +4)
Z_RETRACT_WOBBLE = 10.0              # pusher raised for the wobble points (hand access to the clamp)

# --- frame: printed (DESIGN 6.1) ---------------------------------------------------------------
# The bench body is printed. The parts that set accuracy stay bought: the AS5311 (position at
# the tip), the load cell, the PCBs. The Z motion is two bought 8 mm rods + LM8UU bushings and a
# T8 lead screw; the rods (not the plastic) define straightness, and the encoder makes the screw
# and the frame stiffness drop out of the position path.
BASE = (-80.0, 80.0, -65.0, 195.0)   # printed waffle base outline x0, x1, y0, y1
BASE_TOP_Z = -40.0                   # rib tops = mounting plane for the foot, strip post, pedestal
BASE_SKIN = 4.0                      # solid floor under the ribs
BASE_RIB = (10.0, 3.0, 40.0)         # rib height, thickness, pitch
SEAT_TOP_Z = -12.0                   # XY slide top = socket block bottom (was the XY micrometer stage top)
SOCKET_BLOCK_TOP_Z = -PLATE_T
PEDESTAL = 48.0                      # half width of the socket pedestal (printed into the base)
XY_SLIDE = (80.0, 8.0)               # printed XY slide: size, thickness (clamped to the pedestal; 8 mm for the edge inserts)
XY_SLIDE_CLAMPS = ((35.0, 35.0), (-35.0, 35.0), (35.0, -35.0), (-35.0, -35.0))   # M3 through d6 holes: +-1.3 mm travel
XY_ADJ_HOLE = 6.0
XY_LUG = (42.0, 48.0)                # adjuster lugs on the pedestal (-X and -Y sides only): inner / outer face
XY_LUG_TOP_Z = -8.0
XY_PUSH_Z = SEAT_TOP_Z - XY_SLIDE[1] / 2      # adjusters act on the slide mid-plane
# push-pull adjusters, both screws of an axis on one side (the other sides are blocked by the strip
# post and the Z foot): (side, push screw offset, pull screw offset, lug span) along the lug face.
# push = threaded in a lug insert, tip on the slide edge; pull = through a d6 lug hole (fender
# washer, +-1.3 mm for the other axis) into an insert in the slide edge
XY_ADJ = (("-X", 6.0, -6.0, (-14.0, 14.0)), ("-Y", -20.0, -12.0, (-24.0, -6.0)))
STRIP_POST = (8.0, 12.0)             # strip post thickness (x), half width (y); strip glued on its -x face
# Z axis (bought commodity parts, printed foot / top / carriage)
ZROD_D = 8.0                         # 2x 8 mm h8 chrome rods, 250 mm
ZROD_L = 250.0
ZROD_X = 28.0                        # rods at (+-28, ZROD_Y)
ZROD_Y = 64.0
ZROD_Z0 = -38.0
LM8UU = (15.0, 24.0)                 # OD, length; 2 on the -X rod, 1 on the +X rod (no over-constraint)
LEAD_X = 0.0                         # T8 lead screw in the tip's X-Z plane: the press force makes no moment about
LEAD_D = 8.0                         # Y (the axis that tilts the 48 mm encoder arm); a constant brass bias weight
BIAS_BRASS = (-30.0, -18.0, 28.0, 40.0, 20.0)  # keeps the bushing play on one side (x0, x1, y0, y1, h; ~24 g, DESIGN 6.6)
LEAD_L = 250.0
LEAD_Z0 = -26.0
LEAD_MM = 2.0                        # T8x2 (single start): firmware Z_LEAD_NM
NUT_T8 = (22.0, 3.5, 10.2, 12.0)     # flange d, flange t, body d, body length (brass, anti-backlash)
NUT_T8_SPRING = (14.0, 17.0)         # anti-backlash spring + second nut below the body: envelope d, length (assumed)
NUT_T8_HOLES = (16.0, 3.4)           # 4x M3 on a 16 mm PCD in the flange (common T8 nut pattern)
NUT_T8_PILOT = 8.0                   # M3 thread-forming screws into PA-CF pilots (d2.6 printed), depth
BRG_608 = (22.0, 8.0, 7.0)
FOOT = (-40.0, 40.0, 52.0, 80.0, -8.0)        # printed foot: x0, x1, y0, y1, top z (on the base)
ZTOP = (-40.0, 40.0, 40.0, 88.0, 192.0, 212.0)  # printed top bridge: rod tops, motor cage above
COUPLER = (19.0, 25.0)               # 5 x 8 flexible coupler d, length (between bridge and motor)
MOTOR_NEMA17 = (42.3, 42.3, 20.0)    # 20 mm pancake NEMA17, ~200 mm above the sensor
MOTOR_HOLES = 31.0
CARRIAGE = (-36.0, 36.0, 24.0, 74.0, 56.0)    # printed carriage: x0, x1, y0, y1, height (bottom = load-cell top)
MAIN_BOARD = (100.0, 80.0)           # pcb/main-board outline (x, y)
MAIN_BOARD_XY = (-50.0, 105.0)       # behind the Z axis, >= 100 mm from the sensor
MAIN_BOARD_HOLE_INSET = 3.5          # pcb/main-board M3 holes at 3.5 mm from each corner
FOOT_SCREWS = ((16.0, 56.0), (-16.0, 56.0), (16.0, 74.0), (-16.0, 74.0))   # M3 x 16 into base inserts, clear of rods / 608
PINCH_X = 35.0                       # rod pinch bolts (along Y) at x = +-35, nuts in drop-in slots from the top
PINCH_SEAT_Y = 72.0                  # pinch bolt head seat (counterbore floor) in the foot and the top bridge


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
PRINT_BED = (300.0, 300.0, 300.0)    # conservative usable volume (H2D: 325 x 320 per nozzle, 300 x 320 for both)
INSERT_M3 = 4.0                      # heat-set brass insert holes (M3: d4.0 x 5.7, M2.5: d3.6, M2: d3.2)
INSERT_M25 = 3.6
INSERT_M2 = 3.2
# fasteners (head, washer, shank, nut solids: rig.py FASTENERS; ISO 4762 socket heads, ISO 4032 nuts)
SCREW_M2 = (2.0, 3.8, 2.0)            # (shank d, head d, head h)
SCREW_M25 = (2.5, 4.5, 2.5)
SCREW_M3 = (3.0, 5.5, 3.0)
SCREW_M4 = (4.0, 7.0, 4.0)
NUT_M3 = (5.5, 2.4)                   # across flats, height
WASHER_M3_FENDER = (9.0, 0.8)         # OD, thickness (slide clamps over the d6 adjustment holes)
WASHER_M3 = (7.0, 0.5)
INSERT_LEN = {2.0: 3.0, 2.5: 4.0, 3.0: 5.7}   # heat-set insert length by thread d
HEX_KEY = {2.0: 1.5, 2.5: 2.0, 3.0: 2.5, 4.0: 3.0}
HEAD_RECESS_M25 = (5.0, 2.8)          # counterbore (d, depth) for the carrier screw heads
HOLE_COMP = 0.10                     # FDM hole compensation applied to the plate cutout coupons (+ per side / 2)
PLATE_COUPON_CUTOUTS = (14.00, 14.05, 14.10)   # printed plate coupons (FDM holes come out small)
