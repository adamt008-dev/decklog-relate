"""Hand-authored ship stories. Synthetic observations only.

Note keys: source (readable ID; omit to keep the capture private), private (the
technician's own wording, never shown to anyone else), shared (the wording the
technician authorized), equipment, issue, status, supersedes, conflicts.
"""
from .base import DEMO

# Unmistakably private test phrase planted in the original of pending HL-09.
PRIVATE_SENTINEL = "PURPLE-HERON-PRIVATE-7731"

ISSUES = [
    {"id": "iss-chart-sync", "ws": DEMO, "label": "Chart sync stall after console start",
     "keywords": ["chart sync", "sync", "sync workaround", "sync stall"]},
]


def _n(source, private, shared, equipment=None, **kw):
    return {"source": source, "private": private, "shared": shared, "equipment": equipment,
            "reviewer": "rev-ines", **kw}


def _p(private):
    return {"private": private}


def _v(vid, loc, date, by, purpose, notes):
    return {"id": vid, "ws": DEMO, "location": loc, "date": date, "by": by,
            "purpose": purpose, "notes": notes}


VISITS = [
    # ---- MV Coral Spire: the sister ship whose CS-07 retires the old workaround ----
    _v("v-CS-1", "loc-coral-spire", "2026-06-18", "tech-malik", "Bridge electronics round", [
        _n("CS-01", "radar hdg marker off a hair, soft reset sorted it",
           "Radar display heading marker was slightly off; a soft reset realigned it.", "CS-RAD-1"),
        _n("CS-02", "sync hung again after boot. restart sync svc from maint menu, works every time",
           "When chart sync stalls after console start, restart the sync service from the maintenance menu.",
           "CS-CON-1", issue="iss-chart-sync", issue_rel="FIXES"),
        _n("CS-03", "hvac ctrl filter light on, swapped filter",
           "HVAC controller showed the filter reminder; filter replaced and reminder cleared.", "CS-HVC-1"),
    ]),
    _v("v-CS-2", "loc-coral-spire", "2026-09-05", "tech-rosa", "Console battery and radar check", [
        _n("CS-04", "console backup batt swapped, clock held thru power cycle",
           "Bridge console backup battery replaced; the clock held through a power cycle.", "CS-CON-1"),
        _n("CS-05", "radar range rings fine on all scales",
           "Radar display range rings checked on every scale; all drew correctly.", "CS-RAD-1"),
        _p("second mate wants a call before next visit - my reminder only"),
    ]),
    _v("v-CS-3", "loc-coral-spire", "2026-11-12", "tech-malik", "Post-update console check", [
        _n("CS-06", "hvac setpoint drifting 1 deg, recalibrated",
           "HVAC controller setpoint read one degree high; recalibrated and verified.", "CS-HVC-1"),
        _n("CS-07", "after 2.4 update sync fixes itself in <1 min. old restart trick not needed anymore!",
           "After the 2.4 console update the older sync workaround is obsolete: chart sync recovers "
           "by itself within a minute and restarting the sync service is no longer needed.",
           "CS-CON-1", issue="iss-chart-sync", issue_rel="FIXES", supersedes="CS-02"),
    ]),
    # ---- MV Harbor Light: local history plus the staged pending correction ----
    _v("v-HL-1", "loc-harbor-light", "2026-08-14", "tech-rosa", "Quarterly bridge check", [
        _n("HL-01", "console boot slow ~4 min, mate grumbling",
           "Bridge console took about four minutes to finish booting; no faults were logged afterwards.",
           "HL-CON-1"),
        _n("HL-02", "repeater dimmer knob stiff, tracks master fine",
           "Gyro repeater dimmer knob is stiff, but the display tracks the master heading correctly.",
           "HL-GYR-1"),
        _n("HL-03", "bilge float test ok both channels",
           "Bilge pump controller float test passed on both channels.", "HL-BLG-1"),
        _p("ask chief about spare fuses - personal reminder"),
    ]),
    _v("v-HL-2", "loc-harbor-light", "2026-10-02", "tech-malik", "Chart sync complaint", [
        _n("HL-04", "sync stalled once after start. crew used the old restart-the-service trick",
           "Chart sync stalled once after console start; the crew cleared it with the older "
           "restart-the-sync-service workaround.",
           "HL-CON-1", issue="iss-chart-sync", issue_rel="REPORTS"),
        _n("HL-05", "repeater dimmer knob replaced",
           "Gyro repeater dimmer knob replaced; brightness now adjusts smoothly.", "HL-GYR-1"),
        _n("HL-06", "console fan sounds rough?? maybe failing",
           "Bridge console cooling fan may be failing.", "HL-CON-1", status="rejected",
           review_note="Not reproduced on inspection; no evidence beyond one impression."),
    ]),
    _v("v-HL-3", "loc-harbor-light", "2026-11-20", "tech-rosa", "Follow-up after console update", [
        _n("HL-07", "bilge ctrl alarm buzzer weak, swapped buzzer",
           "Bilge pump controller alarm buzzer was faint; buzzer replaced and tested.", "HL-BLG-1"),
        _n("HL-08", "photo of new console label plate",
           "Bridge console label plate renewed after the update; photo shows the new revision label.",
           "HL-CON-1", kind="photo", caption="New revision label on the bridge console",
           media="seed/HL-08.png", share_media=True),
        _n("HL-09", f"{PRIVATE_SENTINEL} sync came back on its own 3 starts running, "
                    "skipper says stop telling crew to restart the service",
           "After the 2.4 console update on Harbor Light, chart sync recovered on its own in three "
           "consecutive starts; the restart workaround was not needed.",
           "HL-CON-1", issue="iss-chart-sync", issue_rel="FIXES", status="pending",
           finding_kind="correction", supersedes="HL-04"),
    ]),
    # ---- MV Silver Tern: same keyword, different console model (the trap) ----
    _v("v-ST-2", "loc-silver-tern", "2026-10-21", "tech-rosa", "Bridge console complaint", [
        _n("ST-03", "M5 console sync stalls too, restart of sync svc still clears it here",
           "Chart sync stalls on this older console; restarting the sync service still clears it.",
           "ST-CON-1", issue="iss-chart-sync", issue_rel="FIXES"),
        _n("ST-04", "winch panel estop lamp out, lamp replaced",
           "Winch panel emergency-stop lamp was out; lamp replaced and stop circuit tested.", "ST-WIN-1"),
    ]),
]
