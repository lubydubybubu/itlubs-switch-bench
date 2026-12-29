"""Shared dimensions for the switch bench CAD (mm). Keep in step with DESIGN.md and sim/.

Frame: origin = switch centre on the plate top surface, X right, Y back (away from
the user), Z up. Positions are the "home" pose (pusher at home, 1.4 mm above the stub, stem at
rest). rig.py moves the pusher chain, the stem group and the wobble spring for the other poses.
"""

# --- MX-style mounting (DESIGN 3.3, 6.2) --------------------------------------------
PLATE_T = 1.5            # plate thickness, top at Z = 0
PLATE_CUTOUT = 14.0      # square switch cutout
PLATE_SIZE = 44.0
PCB_TOP_Z = -5.0         # sensor card top = 5.0 mm below plate top (keyboard position)
CARD_T = 1.6
CARD_SIZE = 22.0
SOCKET_SIZE = 60.0       # socket block footprint (= XY stage top); plate 44 sits in the middle
SWITCH_POCKET = 16.0     # opening above the card; the 3 mm ring around it is the card datum
CARRIER_FLANGE = 32.0    # card carrier (inserted from below), flange in a counterbore
CARRIER_FLANGE_T = 2.5
CARD_SCREWS = ((9.5, 9.5), (-9.5, -9.5))    # M2 from below through the card into the datum ring
CARD_DOWELS = ((-9.5, 9.5), (9.5, -9.5))    # d2 pins pressed into the datum ring
STAGE_SCREWS = ((25.0, 0.0), (-25.0, 0.0), (0.0, 25.0), (0.0, -25.0))   # M3 from the top into the XY stage

# --- Hall sensor (TMAG5170-class VSSOP-8 placeholder) ------------------------------------
SENSOR_PKG = (3.0, 3.0, 1.1)        # x, y, z
SENSOR_DIE_Z = PCB_TOP_Z + 0.55      # die plane ~ mid package (assumed)

# --- switch and magnet (sim/magnet_sim.py ASSUMPTIONS) ------------------------------
TRAVEL = 4.0
MAGNET_D = 3.0
MAGNET_H = 2.0
GAP_BOTTOM = 2.0                     # magnet bottom face -> die at bottom-out
MAGNET_BOTTOM_REST_Z = SENSOR_DIE_Z + GAP_BOTTOM + TRAVEL   # = +1.55
HOUSING_TOP_Z = 6.0                  # upper housing top above plate (placeholder)
HOUSING_BOTTOM_Z = -3.6              # bottom housing stops above the sensor package
STEM_TOP_REST_Z = 13.6               # cross top at rest (placeholder, MX-like)
CROSS = (4.1, 1.3, 3.6)              # arm length, arm width, cross height

# --- stub (printed, resin) ------------------------------------------------------------
STUB_D = 8.0                         # straight outer wall = side-force contact surface
STUB_SLOT_DEPTH = 3.2                # how far the cross goes into the stub
STUB_TOP_WALL = 1.2                  # solid flat top above the cross (ball contact, target)
STUB_BOTTOM_Z = STEM_TOP_REST_Z - STUB_SLOT_DEPTH          # 10.4
STUB_TOP_Z = STEM_TOP_REST_Z + STUB_TOP_WALL               # 14.8
CROSS_FIT = 0.0                      # per-side clearance on the cross slot; set from the coupon test
COUPON_FITS = (-0.02, 0.0, 0.02, 0.04)   # per-side clearances printed as fit coupons

# --- pusher chain ---------------------------------------------------------------------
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
Z_RETRACT_WOBBLE = 10.0              # pusher raised for wobble so the camera sees the stub top

# --- frame ----------------------------------------------------------------------------
BASE = (-160.0, 190.0, -100.0, 110.0, 8.0)   # x0, x1, y0, y1, thickness
BASE_TOP_Z = -40.0
XY_MICRO = (60.0, 60.0, 28.0)        # manual XY micrometer stage under the socket
SOCKET_BLOCK_TOP_Z = -PLATE_T
COLUMN_Y = (65.0, 85.0)              # 2040 column, 40 along X
COLUMN_TOP_Z = 300.0
STAGE_Z = (130.0, 250.0)
MOTOR_NEMA11 = (28.0, 28.0, 32.0)
CAM_DIST = 70.0                      # camera front to stub top
CAM_TILT_DEG = 30.0                  # from vertical, tilt plane = Y-Z (camera at -Y): image X is height-free

# --- wobble: manual angle index + one calibrated non-magnetic spring (DESIGN 5) ----------
INDEX_Z = (7.5, 10.5)                # index plate (aluminium) on 4 posts from the socket block
INDEX_ID = 32.0
INDEX_STEP_DEG = 30.0
INDEX_POSTS = ((26.0, 26.0), (-26.0, 26.0), (26.0, -26.0), (-26.0, -26.0))
SPRING_D = 0.5                       # phosphor-bronze wire, horizontal cantilever along the tangent
SPRING_L = 25.0
SPRING_Z = 12.5                      # contact height on the stub wall (stub spans 10.4-14.8 at rest)
SPRING_PRELOAD = 1.5                 # free tip sits 1.5 mm inside the wall -> F = k (1.5 - d)
TIP_BALL_D = 1.0                     # ruby ball glued on the wire end (straight-wall contact)
CLAMP_TOP_Z = 13.2
REF_POST_XY = (25.0, 25.0)           # fixed reference bridge (target at stub-top height)
REF_R = 5.5                          # reference mark distance from the axis
