"""Synthetic fleet: five fictional ships, five fictional cell sites, plus a tiny
second workspace used only for isolation tests. Everything here is invented."""

DEMO, ISO = "ws-demo", "ws-iso"

WORKSPACES = [
    {"id": DEMO, "name": "DeckLog demo fleet (synthetic)"},
    {"id": ISO, "name": "Isolation test workspace (synthetic)"},
]

USERS = [
    {"id": "tech-rosa", "ws": DEMO, "name": "Rosa Vance (demo technician)", "role": "technician"},
    {"id": "tech-malik", "ws": DEMO, "name": "Malik Osei (demo technician)", "role": "technician"},
    {"id": "rev-ines", "ws": DEMO, "name": "Ines Calder (demo reviewer)", "role": "reviewer"},
    {"id": "rev-jonah", "ws": DEMO, "name": "Jonah Reyes (demo reviewer)", "role": "reviewer"},
    {"id": "tech-tam", "ws": ISO, "name": "Tam Ibarra (isolation technician)", "role": "technician"},
    {"id": "rev-uma", "ws": ISO, "name": "Uma Dell (isolation reviewer)", "role": "reviewer"},
]

# (id, name, equipment class)
_MODELS = [
    ("m-navcon-m7", "Navcon M7", "bridge console"),
    ("m-navcon-m5", "Navcon M5", "bridge console"),
    ("m-polaris-g2", "Polaris G2", "gyro repeater"),
    ("m-tidewatch-p3", "Tidewatch P3", "bilge pump controller"),
    ("m-sweepline-r5", "Sweepline R5", "radar display"),
    ("m-coolstream-h1", "Coolstream H1", "HVAC controller"),
    ("m-haulmaster-w2", "Haulmaster W2", "winch panel"),
    ("m-voltmark-g6", "Voltmark G6", "generator panel"),
    ("m-teleview-t4", "TeleView T4", "telemetry display"),
    ("m-teleview-t2", "TeleView T2", "telemetry display"),
    ("m-amprail-r3", "Amprail R3", "rectifier shelf"),
    ("m-cellbank-b8", "Cellbank B8", "battery string"),
    ("m-frostline-c2", "Frostline C2", "cabinet cooler"),
    ("m-latchguard-d1", "Latchguard D1", "door alarm sensor"),
    ("m-sitepower-s4", "Sitepower S4", "standby generator controller"),
]
MODELS = [{"id": i, "ws": DEMO, "name": n, "cls": c} for i, n, c in _MODELS] + [
    {"id": "m-iso-console", "ws": ISO, "name": "Navcon M7", "cls": "bridge console"}
]


def _eq(eid, label, model, area, *aliases):
    return {"id": eid, "label": label, "model": model, "area": area, "aliases": list(aliases)}


def _ship(lid, name, code, aliases, equipment, ws=DEMO):
    return {"id": lid, "ws": ws, "kind": "ship", "name": name, "code": code,
            "aliases": aliases, "area_label": "Deck", "equipment": equipment}


def _site(lid, name, code, aliases, equipment):
    return {"id": lid, "ws": DEMO, "kind": "cell_site", "name": name, "code": code,
            "aliases": aliases, "area_label": "Cabinet", "equipment": equipment}


LOCATIONS = [
    _ship("loc-harbor-light", "MV Harbor Light", "HL", ["harbor light", "the light"], [
        _eq("HL-CON-1", "Bridge console", "m-navcon-m7", "Bridge deck", "nav console", "M7"),
        _eq("HL-GYR-1", "Gyro repeater", "m-polaris-g2", "Bridge deck", "repeater"),
        _eq("HL-BLG-1", "Bilge pump controller", "m-tidewatch-p3", "Engine deck", "bilge panel"),
    ]),
    _ship("loc-coral-spire", "MV Coral Spire", "CS", ["coral spire", "spire"], [
        _eq("CS-CON-1", "Bridge console", "m-navcon-m7", "Bridge deck", "nav console", "M7"),
        _eq("CS-RAD-1", "Radar display", "m-sweepline-r5", "Bridge deck", "radar"),
        _eq("CS-HVC-1", "HVAC controller", "m-coolstream-h1", "Accommodation deck", "air handler"),
    ]),
    _ship("loc-silver-tern", "MV Silver Tern", "ST", ["silver tern", "tern"], [
        _eq("ST-CON-1", "Bridge console", "m-navcon-m5", "Bridge deck", "nav console", "M5"),
        _eq("ST-BLG-1", "Bilge pump controller", "m-tidewatch-p3", "Engine deck", "bilge panel"),
        _eq("ST-WIN-1", "Winch panel", "m-haulmaster-w2", "Main deck", "winch"),
    ]),
    _ship("loc-juniper-bay", "MV Juniper Bay", "JB", ["juniper bay", "juniper"], [
        _eq("JB-RAD-1", "Radar display", "m-sweepline-r5", "Bridge deck", "radar"),
        _eq("JB-GEN-1", "Generator panel", "m-voltmark-g6", "Engine deck", "genset panel"),
        _eq("JB-HVC-1", "HVAC controller", "m-coolstream-h1", "Accommodation deck", "air handler"),
    ]),
    _ship("loc-beacon-vale", "MV Beacon Vale", "BV", ["beacon vale", "beacon"], [
        _eq("BV-GYR-1", "Gyro repeater", "m-polaris-g2", "Bridge deck", "repeater"),
        _eq("BV-GEN-1", "Generator panel", "m-voltmark-g6", "Engine deck", "genset panel"),
        _eq("BV-WIN-1", "Winch panel", "m-haulmaster-w2", "Main deck", "winch"),
    ]),
    _site("loc-alder-ridge", "Alder Ridge", "SITE-AR-104", ["alder ridge", "alder"], [
        _eq("AR-TEL-1", "Telemetry display", "m-teleview-t4", "Cabinet A", "status screen", "T4"),
        _eq("AR-REC-1", "Rectifier shelf", "m-amprail-r3", "Cabinet B", "rectifier"),
        _eq("AR-BAT-1", "Battery string", "m-cellbank-b8", "Cabinet B", "batteries"),
    ]),
    _site("loc-pine-crossing", "Pine Crossing", "SITE-PC-221", ["pine crossing", "pine"], [
        _eq("PC-TEL-1", "Telemetry display", "m-teleview-t4", "Cabinet A", "status screen", "T4"),
        _eq("PC-COL-1", "Cabinet cooler", "m-frostline-c2", "Cabinet A", "cooler"),
        _eq("PC-BAT-1", "Battery string", "m-cellbank-b8", "Cabinet B", "batteries"),
    ]),
    _site("loc-copper-bend", "Copper Bend", "SITE-CB-309", ["copper bend", "copper"], [
        _eq("CB-TEL-1", "Telemetry display", "m-teleview-t2", "Cabinet A", "status screen", "T2"),
        _eq("CB-REC-1", "Rectifier shelf", "m-amprail-r3", "Cabinet B", "rectifier"),
        _eq("CB-DOR-1", "Door alarm sensor", "m-latchguard-d1", "Cabinet A", "door sensor"),
    ]),
    _site("loc-maple-hollow", "Maple Hollow", "SITE-MH-412", ["maple hollow", "maple"], [
        _eq("MH-REC-1", "Rectifier shelf", "m-amprail-r3", "Cabinet B", "rectifier"),
        _eq("MH-COL-1", "Cabinet cooler", "m-frostline-c2", "Cabinet A", "cooler"),
        _eq("MH-GEN-1", "Standby generator controller", "m-sitepower-s4", "Cabinet C", "genset"),
    ]),
    _site("loc-cedar-flats", "Cedar Flats", "SITE-CF-518", ["cedar flats", "cedar"], [
        _eq("CF-BAT-1", "Battery string", "m-cellbank-b8", "Cabinet B", "batteries"),
        _eq("CF-GEN-1", "Standby generator controller", "m-sitepower-s4", "Cabinet C", "genset"),
        _eq("CF-DOR-1", "Door alarm sensor", "m-latchguard-d1", "Cabinet A", "door sensor"),
    ]),
    # Isolation workspace: deliberately reuses a demo name and alias.
    _ship("iso-harbor-light", "MV Harbor Light", "HL", ["harbor light"], [
        _eq("ISO-CON-1", "Bridge console", "m-iso-console", "Bridge deck", "nav console", "M7"),
    ], ws=ISO),
]
