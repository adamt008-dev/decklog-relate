"""Supporting history generated from deterministic templates (no randomness).

The hand-authored stories live in ships.py and sites.py. This module fills in
routine visits so every place has a believable timeline. Two door alarm sensors
(CF-DOR-1, CB-DOR-1) deliberately get no record: that is the missing-evidence case.
"""
from .base import DEMO, ISO, LOCATIONS, MODELS

# equipment class -> [(private wording, shareable wording), ...]
TEMPLATES = {
    "bridge console": [
        ("trackball gummy, cleaned it", "{label} trackball cleaned; the pointer moves smoothly again."),
        ("night preset lost, restored", "{label} night brightness preset had been lost; preset restored."),
    ],
    "gyro repeater": [
        ("repeater vs master at 3 bearings, within 1 deg",
         "{label} compared with the master heading at three bearings; within one degree each time."),
        ("lens grubby, wiped", "{label} lens cleaned; readable from the helm position."),
    ],
    "bilge pump controller": [
        ("auto start ok w/ float lift both ch", "{label} auto-start verified with a float lift on each channel."),
        ("lamp test all lit", "{label} indicator lamp test passed; every lamp lit."),
    ],
    "radar display": [
        ("touch cal off, redid cal", "{label} touch panel recalibrated; menu selections register correctly."),
        ("vents dusty, blew out", "{label} cooling vents cleared of dust."),
    ],
    "HVAC controller": [
        ("schedule was a day off, fixed weekday", "{label} schedule was set to the wrong weekday; corrected."),
        ("return air sensor reads sane now", "{label} return-air sensor reading matched a handheld reference."),
    ],
    "winch panel": [
        ("joystick boot split, replaced boot", "{label} joystick boot was split; boot replaced."),
        ("load readout zeroed w/ slack line", "{label} load readout zeroed with the line slack."),
    ],
    "generator panel": [
        ("hour meter logged, oil press gauge steady", "{label} hour meter logged; oil pressure gauge steady at idle."),
        ("panel lamp test fine, one lens cracked + swapped", "{label} lamp test passed; one cracked lens replaced."),
    ],
    "telemetry display": [
        ("screen protector peeling, replaced", "{label} screen protector was peeling; replaced."),
        ("mount bolts loose, snugged", "{label} mounting bolts were loose; tightened."),
    ],
    "rectifier shelf": [
        ("output volts on spec at shelf terminals", "{label} output voltage measured at the shelf terminals; within specification."),
        ("blank plate missing slot 4, fitted", "{label} had an open slot; blanking plate fitted."),
    ],
    "battery string": [
        ("block temps even, no swelling", "{label} block temperatures were even; no swelling seen."),
        ("vent caps all seated", "{label} vent caps checked; all seated."),
    ],
    "cabinet cooler": [
        ("coil fins combed straight", "{label} coil fins straightened; airflow improved."),
        ("door seal on cooler side intact", "{label} door seal inspected; intact."),
    ],
    "standby generator controller": [
        ("exercise run 10 min, transferred clean", "{label} ran a ten-minute exercise cycle and transferred cleanly."),
        ("start batt charger light green", "{label} start-battery charger showed a healthy indicator."),
    ],
}

NO_RECORD = {"CF-DOR-1", "CB-DOR-1"}

# (visit id, location, date, technician, purpose, first source number, equipment ids)
PLAN = [
    ("v-ST-1", "loc-silver-tern", "2026-07-16", "tech-malik", "Deck machinery round", 1, ["ST-BLG-1", "ST-WIN-1"]),
    ("v-ST-3", "loc-silver-tern", "2026-11-25", "tech-malik", "Pre-winter check", 5, ["ST-CON-1", "ST-BLG-1"]),
    ("v-JB-1", "loc-juniper-bay", "2026-06-30", "tech-rosa", "Bridge and engine round", 1, ["JB-RAD-1", "JB-GEN-1"]),
    ("v-JB-2", "loc-juniper-bay", "2026-09-17", "tech-malik", "Accommodation comfort complaint", 3, ["JB-HVC-1", "JB-RAD-1"]),
    ("v-JB-3", "loc-juniper-bay", "2026-11-28", "tech-rosa", "Generator panel follow-up", 5, ["JB-GEN-1", "JB-HVC-1"]),
    ("v-BV-1", "loc-beacon-vale", "2026-07-22", "tech-malik", "Quarterly round", 1, ["BV-GYR-1", "BV-GEN-1"]),
    ("v-BV-2", "loc-beacon-vale", "2026-10-08", "tech-rosa", "Winch service", 3, ["BV-WIN-1", "BV-GYR-1"]),
    ("v-BV-3", "loc-beacon-vale", "2026-12-01", "tech-malik", "Generator panel check", 5, ["BV-GEN-1", "BV-WIN-1"]),
    ("v-AR-3", "loc-alder-ridge", "2026-12-02", "tech-rosa", "Winter readiness", 5, ["AR-REC-1", "AR-BAT-1"]),
    ("v-PC-3", "loc-pine-crossing", "2026-12-03", "tech-malik", "Winter readiness", 5, ["PC-BAT-1", "PC-COL-1"]),
    ("v-CB-2", "loc-copper-bend", "2026-10-29", "tech-rosa", "Routine cabinet inspection", 3, ["CB-REC-1", "CB-TEL-1"]),
    ("v-CB-3", "loc-copper-bend", "2026-12-04", "tech-malik", "Winter readiness", 5, ["CB-TEL-1", "CB-REC-1"]),
    ("v-CF-1", "loc-cedar-flats", "2026-07-28", "tech-rosa", "Routine cabinet inspection", 1, ["CF-BAT-1", "CF-GEN-1"]),
    ("v-CF-2", "loc-cedar-flats", "2026-10-13", "tech-malik", "Generator exercise", 3, ["CF-GEN-1", "CF-BAT-1"]),
    ("v-CF-3", "loc-cedar-flats", "2026-12-05", "tech-rosa", "Winter readiness", 5, ["CF-BAT-1", "CF-GEN-1"]),
    ("v-MH-3", "loc-maple-hollow", "2026-12-06", "tech-malik", "Winter readiness", 5, ["MH-COL-1", "MH-GEN-1"]),
]


def _index():
    cls = {m["id"]: m["cls"] for m in MODELS}
    out = {}
    for loc in LOCATIONS:
        for eq in loc["equipment"]:
            out[eq["id"]] = (loc, eq, cls[eq["model"]])
    return out


def build_visits() -> list[dict]:
    index, used, visits = _index(), {}, []
    for n, (vid, loc_id, date, by, purpose, first, eq_ids) in enumerate(PLAN):
        notes = []
        for k, eq_id in enumerate(eq_ids):
            assert eq_id not in NO_RECORD
            loc, eq, cls = index[eq_id]
            pick = used.get(eq_id, 0)
            used[eq_id] = pick + 1
            private, shared = TEMPLATES[cls][pick % len(TEMPLATES[cls])]
            notes.append({
                "source": f"{loc['code'].split('-')[1] if loc['kind'] == 'cell_site' else loc['code']}-{first + k:02d}",
                "private": private, "shared": shared.format(label=eq["label"]),
                "equipment": eq_id, "reviewer": "rev-jonah" if n % 2 else "rev-ines",
            })
        if n % 3 == 0:
            notes.append({"private": "parking/access reminder for myself, not for sharing"})
        visits.append({"id": vid, "ws": DEMO, "location": loc_id, "date": date, "by": by,
                       "purpose": purpose, "notes": notes})
    return visits


ISO_VISITS = [{
    "id": "v-ISO-1", "ws": ISO, "location": "iso-harbor-light", "date": "2026-10-10", "by": "tech-tam",
    "purpose": "Isolation fixture visit",
    "notes": [{
        "source": "ISO-01", "private": "iso private wording ORANGE-FINCH-ISO-4410",
        "shared": "Isolation workspace only: chart sync note on a console that shares a name with the demo fleet.",
        "equipment": "ISO-CON-1", "reviewer": "rev-uma",
    }],
}]
