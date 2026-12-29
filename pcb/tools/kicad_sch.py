#!/usr/bin/env python3
"""KiCad 9 schematic writer used by gen_sch.py (library only, no design data).

Copied from itlubs-latency-bench hardware/kicad/tools/gen_schematic.py (the latency board's
generator, same author) and trimmed to the reusable part: s-expression parser, symbols copied
and flattened from the KiCad 9 standard libraries, Part / Sheet model, R / C / PWR_FLAG helpers,
and the sheet writer that ends every pin in a short wire stub with a net label, power symbol or
no-connect flag (explicit, ERC-checkable connectivity).  gen_sch.py sets the project globals
(PROJECT, DATE, REV, NS, POWER_NETS, project library) before use.
"""
import math
import os
import re
import sys
import uuid

KICAD_SYM_DIR = os.environ.get("KICAD9_SYMBOL_DIR", "/usr/share/kicad/symbols")
KICAD_FP_DIR = os.environ.get("KICAD9_FOOTPRINT_DIR", "/usr/share/kicad/footprints")
PROJECT_FP_LIB = "switchbench"
PROJECT_FP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", PROJECT_FP_LIB + ".pretty")
PROJECT = "switch-bench"
SCH_VERSION = "20250114"
NS = uuid.UUID("5d0f3c2e-8a51-4f7e-9b0e-1f2a3b4c5d6e")
STUB = 2.54
POWER_NETS = {"GND": "power:GND", "+3V3": "power:+3V3", "+5V": "power:+5V", "+12V": "power:+12V"}
DATE = "2026-12-23"
REV = "1.0"


def uid(*parts):
    return str(uuid.uuid5(NS, "/".join(str(p) for p in parts)))


# ---------------------------------------------------------------- s-expr
def parse(text):
    toks = re.findall(r'"(?:[^"\\]|\\.)*"|\(|\)|[^\s()"]+', text)
    stack = [[]]
    for t in toks:
        if t == "(":
            stack.append([])
        elif t == ")":
            node = stack.pop()
            stack[-1].append(node)
        else:
            stack[-1].append(t)
    return stack[0]


def ser(e, ind=1):
    if not isinstance(e, list):
        return e
    if all(not isinstance(x, list) for x in e):
        return "(" + " ".join(e) + ")"
    out = "(" + " ".join(x for x in e if not isinstance(x, list))
    for x in e:
        if isinstance(x, list):
            out += "\n" + "\t" * ind + ser(x, ind + 1)
    return out + ")"


def uq(t):
    return t[1:-1].replace('\\"', '"') if t.startswith('"') else t


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def fmt(v):
    v = round(v, 4)
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


_libcache = {}


def lib_tree(lib):
    if lib not in _libcache:
        with open(os.path.join(KICAD_SYM_DIR, lib + ".kicad_sym")) as f:
            _libcache[lib] = parse(f.read())[0]
    return _libcache[lib]


def lib_symbol(lib, name):
    for e in lib_tree(lib):
        if isinstance(e, list) and e[0] == "symbol" and uq(e[1]) == name:
            return e
    raise KeyError(f"{lib}:{name} not found in KiCad libraries")


def flatten(lib, name):
    """Return the symbol with any (extends ...) resolved, as KiCad embeds it."""
    sym = lib_symbol(lib, name)
    ext = [c for c in sym if isinstance(c, list) and c[0] == "extends"]
    if not ext:
        return [x for x in sym]
    parent_name = uq(ext[0][1])
    parent = flatten(lib, parent_name)
    child_props = {uq(c[1]): c for c in sym if isinstance(c, list) and c[0] == "property"}
    out = ["symbol", q(name)]
    for c in parent[2:]:
        if isinstance(c, list) and c[0] == "property" and uq(c[1]) in child_props:
            out.append(child_props.pop(uq(c[1])))
        elif isinstance(c, list) and c[0] == "symbol":
            sub = uq(c[1])
            out.append(["symbol", q(name + sub[len(parent_name):])] + c[2:])
        else:
            out.append(c)
    # child-only properties go before the unit sub-symbols
    idx = next(i for i, c in enumerate(out) if isinstance(c, list) and c[0] == "symbol")
    for c in child_props.values():
        out.insert(idx, c)
        idx += 1
    return out


def sym_pins(sym):
    pins = []

    def walk(e):
        for x in e:
            if isinstance(x, list):
                if x[0] == "pin":
                    at = next(c for c in x if isinstance(c, list) and c[0] == "at")
                    nm = next(c for c in x if isinstance(c, list) and c[0] == "name")
                    no = next(c for c in x if isinstance(c, list) and c[0] == "number")
                    pins.append(dict(number=uq(no[1]), name=uq(nm[1]), type=x[1],
                                     x=float(at[1]), y=float(at[2]), a=int(float(at[3]))))
                else:
                    walk(x)

    walk(sym)
    return pins


def prop(sym, key):
    for c in sym:
        if isinstance(c, list) and c[0] == "property" and uq(c[1]) == key:
            return uq(c[2])
    return ""


# ---------------------------------------------------------------- model
class Part:
    def __init__(self, sheet, lib_id, ref, value, at, rot, fp, nets, default_nc, dnp):
        self.sheet, self.lib_id, self.ref, self.value = sheet, lib_id, ref, value
        at = (round(round(at[0] / 1.27) * 1.27, 4), round(round(at[1] / 1.27) * 1.27, 4))  # 50 mil grid
        self.at, self.rot, self.nets, self.default_nc, self.dnp = at, rot, nets, default_nc, dnp
        lib, name = lib_id.split(":")
        self.sym = flatten(lib, name)
        self.pins = sym_pins(self.sym)
        self.fp = fp if fp is not None else prop(self.sym, "Footprint")
        self.datasheet = prop(self.sym, "Datasheet") or "~"
        self.description = prop(self.sym, "Description")
        self.resolve()

    def resolve(self):
        by_num = {p["number"]: p for p in self.pins}
        assign = {}
        for key, net in self.nets.items():
            key = str(key)
            if key in by_num:
                assign[key] = net
            else:
                hits = [p["number"] for p in self.pins if p["name"] == key]
                if not hits:
                    raise KeyError(f"{self.ref}: no pin '{key}'")
                for h in hits:
                    assign.setdefault(h, net)
        for p in self.pins:
            if p["number"] not in assign:
                if p["type"] == "no_connect":
                    continue
                if self.default_nc:
                    assign[p["number"]] = None
                else:
                    raise KeyError(f"{self.ref}: pin {p['number']} ({p['name']}) unassigned")
        self.assign = assign

    def xform(self, px, py):
        r = math.radians(self.rot)
        x = px * math.cos(r) - py * math.sin(r)
        y = px * math.sin(r) + py * math.cos(r)
        return (round(self.at[0] + x, 4), round(self.at[1] - y, 4))

    def endpoints(self):
        """Unique pin endpoints: (x, y, outward_dir_deg, net)."""
        seen = {}
        for p in self.pins:
            if p["number"] not in self.assign:
                continue
            pos = self.xform(p["x"], p["y"])
            d = (p["a"] + self.rot + 180) % 360
            net = self.assign[p["number"]]
            if pos in seen:
                if seen[pos][3] != net:
                    raise ValueError(f"{self.ref}: stacked pins at {pos} on different nets")
                continue
            seen[pos] = (pos[0], pos[1], d, net)
        return list(seen.values())


class Sheet:
    def __init__(self, name, file, title, paper="A3"):
        self.name, self.file, self.title, self.paper = name, file, title, paper
        self.parts, self.texts = [], []

    def part(self, lib_id, ref, value, at, rot=0, fp=None, nets=None, default_nc=False, dnp=False):
        if _GONE:
            return None
        p = Part(self, lib_id, ref, value, at, rot, fp, nets or {}, default_nc, dnp)
        self.parts.append(p)
        return p

    def text(self, s, at, size=1.27):
        if not _GONE:
            self.texts.append((s, at, size))


# `with removed():` builds parts without writing them (they still take their reference
# numbers); kept from the latency board's generator, unused by gen_sch.py.
_GONE = False


class removed:
    def __enter__(self):
        global _GONE
        _GONE = True

    def __exit__(self, *exc):
        global _GONE
        _GONE = False


_refcount = {}


def ref(prefix):
    _refcount[prefix] = _refcount.get(prefix, 0) + 1
    return f"{prefix}{_refcount[prefix]}"


# ---------------------------------------------------------------- design
FP_R = "Resistor_SMD:R_0603_1608Metric"
FP_R0402 = "Resistor_SMD:R_0402_1005Metric"
FP_C = "Capacitor_SMD:C_0603_1608Metric"
FP_C0805 = "Capacitor_SMD:C_0805_2012Metric"
FP_LED = "LED_SMD:LED_0603_1608Metric"


def R(sh, value, at, n1, n2, rot=0, dnp=False, ref_=None):
    return sh.part("Device:R", ref_ or ref("R"), value, at, rot, FP_R, {"1": n1, "2": n2}, dnp=dnp)


def C(sh, value, at, n1="+3V3", n2="GND", fp=FP_C, rot=0):
    return sh.part("Device:C", ref("C"), value, at, rot, fp, {"1": n1, "2": n2})


def flag(sh, net, at):
    return sh.part("power:PWR_FLAG", ref("#FLG"), "PWR_FLAG", at, 0, "", {"1": net})


# (tools/edge_footprints.py: KiCad footprint, silk stopped short of the board edge)


# ---------------------------------------------------------------- writer
def lib_symbols_block(lib_ids):
    seen, out = set(), []
    for lib_id in lib_ids:
        if lib_id in seen:
            continue
        seen.add(lib_id)
        s = flatten(*lib_id.split(":"))
        s[1] = q(lib_id)
        out.append(ser(s, 2))
    return "\t(lib_symbols\n\t\t" + "\n\t\t".join(out) + "\n\t)\n"


def eff(justify=None, hide=False):
    s = "(effects (font (size 1.27 1.27))"
    if justify:
        s += f" (justify {justify})"
    if hide:
        s += " (hide yes)"
    return s + ")"


def symbol_instance(p, path, ref_, value, at, rot, extra_props=None):
    lib_id = p if isinstance(p, str) else p.lib_id
    key = (path, ref_)
    x, y = at
    out = [f'\t(symbol (lib_id {q(lib_id)}) (at {fmt(x)} {fmt(y)} {rot}) (unit 1)',
           f'\t\t(exclude_from_sim no) (in_bom {"no" if ref_.startswith("#") else "yes"})'
           f' (on_board {"no" if ref_.startswith("#") else "yes"}) (dnp {"yes" if extra_props and extra_props.get("dnp") else "no"})',
           f'\t\t(uuid {q(uid("sym", *key))})']
    props = extra_props["props"]
    for name, val, pat, hide, just in props:
        out.append(f'\t\t(property {q(name)} {q(val)} (at {fmt(pat[0])} {fmt(pat[1])} 0) {eff(just, hide)})')
    for num in extra_props["pins"]:
        out.append(f'\t\t(pin {q(num)} (uuid {q(uid("pin", *key, num))}))')
    out.append(f'\t\t(instances (project {q(PROJECT)} (path {q(path)} (reference {q(ref_)}) (unit 1))))')
    out.append("\t)")
    return "\n".join(out)


def write_sheet(sheet, path, globals_, outdir, sheet_uuid, pcounter):
    items = []
    used = [p.lib_id for p in sheet.parts]
    for p in sheet.parts:
        xs = [p.xform(pp["x"], pp["y"])[0] for pp in p.pins] or [p.at[0]]
        ys = [p.xform(pp["x"], pp["y"])[1] for pp in p.pins] or [p.at[1]]
        hide_ref = p.ref.startswith("#")
        if len(p.pins) > 6:
            rpos, vpos, just = (min(xs), min(ys) - 3.81), (min(xs), min(ys) - 1.27), "left"
        else:
            rpos, vpos, just = (max(xs) + 2.54, p.at[1] - 1.27), (max(xs) + 2.54, p.at[1] + 1.27), "left"
        props = [("Reference", p.ref, rpos, hide_ref, just),
                 ("Value", p.value, vpos, False, just),
                 ("Footprint", p.fp, p.at, True, None),
                 ("Datasheet", p.datasheet, p.at, True, None),
                 ("Description", p.description, p.at, True, None)]
        items.append(symbol_instance(p, path, p.ref, p.value, p.at, p.rot,
                                     {"props": props, "pins": [pp["number"] for pp in p.pins], "dnp": p.dnp}))
        # stubs
        ends = []
        for (x, y, d, net) in p.endpoints():
            if net is None:
                items.append(f'\t(no_connect (at {fmt(x)} {fmt(y)}) (uuid {q(uid("nc", path, p.ref, x, y))}))')
                continue
            dx, dy = round(math.cos(math.radians(d)), 4) * STUB, -round(math.sin(math.radians(d)), 4) * STUB
            ex, ey = round(x + dx, 4), round(y + dy, 4)
            items.append(f'\t(wire (pts (xy {fmt(x)} {fmt(y)}) (xy {fmt(ex)} {fmt(ey)})) (stroke (width 0) (type default))'
                         f' (uuid {q(uid("w", path, p.ref, x, y))}))')
            ends.append((ex, ey, d, net))
        # join contiguous runs of same-net stub ends that face the same way
        groups = {}
        for e in ends:
            axis = round(e[1], 4) if e[2] in (90, 270) else round(e[0], 4)
            groups.setdefault((e[2], axis), []).append(e)
        anchors = []
        for (d, axis), es in groups.items():
            along = (lambda e: e[0]) if d in (90, 270) else (lambda e: e[1])
            es.sort(key=along)
            run = [es[0]]
            for e in es[1:] + [None]:
                if e is not None and e[3] == run[-1][3] and e[3] in POWER_NETS:
                    run.append(e)
                    continue
                for k in range(len(run) - 1):
                    a, b = run[k], run[k + 1]
                    items.append(f'\t(wire (pts (xy {fmt(a[0])} {fmt(a[1])}) (xy {fmt(b[0])} {fmt(b[1])}))'
                                 f' (stroke (width 0) (type default)) (uuid {q(uid("wj", path, p.ref, a[0], a[1]))}))')
                    if k > 0:
                        items.append(f'\t(junction (at {fmt(a[0])} {fmt(a[1])}) (diameter 0) (color 0 0 0 0)'
                                     f' (uuid {q(uid("j", path, p.ref, a[0], a[1]))}))')
                anchors.append(run[0])
                run = [e]
        for (x, y, d, net) in anchors:
            if net in POWER_NETS:
                lid = POWER_NETS[net]
                used.append(lid)
                r = (d + 90) % 360 if net == "GND" else (d - 90) % 360
                pref = ref("#PWR")
                lab_off = (0, 3.81) if net == "GND" else (0, -3.81)
                rr = math.radians(r)
                vx = x + lab_off[0] * math.cos(rr) + lab_off[1] * math.sin(rr)
                vy = y - lab_off[0] * math.sin(rr) + lab_off[1] * math.cos(rr)
                items.append(symbol_instance(lid, path, pref, net, (x, y), r, {
                    "props": [("Reference", pref, (x, y), True, None), ("Value", net, (vx, vy), False, None),
                              ("Footprint", "", (x, y), True, None), ("Datasheet", "", (x, y), True, None),
                              ("Description", "", (x, y), True, None)],
                    "pins": ["1"]}))
            else:
                just = "left" if d in (0, 90) else "right"
                if net in globals_:
                    items.append(f'\t(global_label {q(net)} (shape bidirectional) (at {fmt(x)} {fmt(y)} {d})'
                                 f' (fields_autoplaced yes) {eff(just)} (uuid {q(uid("gl", path, p.ref, x, y))})\n'
                                 f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {fmt(x)} {fmt(y)} {d}) {eff(just, True)}))')
                else:
                    items.append(f'\t(label {q(net)} (at {fmt(x)} {fmt(y)} {d}) {eff(just + " bottom")}'
                                 f' (uuid {q(uid("lb", path, p.ref, x, y))}))')
    for (s, at, size) in sheet.texts:
        items.append(f'\t(text {q(s)} (exclude_from_sim no) (at {fmt(at[0])} {fmt(at[1])} 0)'
                     f' (effects (font (size {size} {size})) (justify left top)) (uuid {q(uid("t", path, s))}))')
    body = (f'(kicad_sch\n\t(version {SCH_VERSION})\n\t(generator "eeschema")\n\t(generator_version "9.0")\n'
            f'\t(uuid {q(sheet_uuid)})\n\t(paper {q(sheet.paper)})\n'
            f'\t(title_block (title {q(sheet.title)}) (date {q(DATE)}) (rev {q(REV)}) (company "itlubs")'
            f' (comment 1 "v{REV} - generated by pcb/tools/gen_sch.py"))\n'
            + lib_symbols_block(used) + "\n".join(items) + "\n\t(embedded_fonts no)\n)\n")
    with open(os.path.join(outdir, sheet.file), "w") as f:
        f.write(body)


def check(sheets):
    nets = {}
    for sh in sheets:
        for p in sh.parts:
            for (_, _, _, net) in p.endpoints():
                if net is not None and not p.ref.startswith("#FLG"):
                    nets.setdefault(net, []).append((sh.file, p.ref))
            if p.fp:
                lib, fp = p.fp.split(":")
                d = PROJECT_FP_DIR if lib == PROJECT_FP_LIB else os.path.join(KICAD_FP_DIR, lib + ".pretty")
                if not os.path.exists(os.path.join(d, fp + ".kicad_mod")):
                    print(f"warning: footprint {p.fp} ({p.ref}) not found", file=sys.stderr)
    for net, conns in sorted(nets.items()):
        if len(conns) < 2:
            print(f"warning: net {net} has a single connection {conns}", file=sys.stderr)
    return {n for n, c in nets.items() if len({f for f, _ in c}) > 1 and n not in POWER_NETS}
