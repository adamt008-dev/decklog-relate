"""Hand-authored cell-site stories. Synthetic observations only."""
from .base import DEMO
from .ships import _n, _p, _v

ISSUES = [
    {"id": "iss-stale-timestamp", "ws": DEMO, "label": "Stale status timestamp on telemetry display",
     "keywords": ["stale", "timestamp", "stale status", "stale timestamp", "last updated"]},
    {"id": "iss-rectifier-fan", "ws": DEMO, "label": "Rectifier shelf fan running continuously",
     "keywords": ["rectifier fan", "fan", "continuous fan", "fan runs"]},
]

VISITS = [
    # ---- Pine Crossing: approved stale-timestamp note on the shared T4 model ----
    _v("v-PC-1", "loc-pine-crossing", "2026-07-09", "tech-malik", "Summer cabinet check", [
        _n("PC-01", "cooler filter grey, swapped",
           "Cabinet cooler filter was clogged; filter replaced and airflow restored.", "PC-COL-1"),
        _n("PC-02", "batt string float volts even across blocks",
           "Battery string float voltage was even across all blocks.", "PC-BAT-1"),
    ]),
    _v("v-PC-2", "loc-pine-crossing", "2026-10-15", "tech-rosa", "Telemetry complaint", [
        _n("PC-03", "status screen says updated 3 days ago but readings are live?! power cycle fixed the stamp",
           "The telemetry display showed a stale status timestamp while its readings were live; "
           "power-cycling the display refreshed the timestamp. Confirm live readings at the "
           "controller before trusting the screen date.",
           "PC-TEL-1", issue="iss-stale-timestamp", issue_rel="REPORTS"),
        _n("PC-04", "cooler condensate tray dry, drain clear",
           "Cabinet cooler condensate drain was clear and the tray dry.", "PC-COL-1"),
        _p("gate code changed, ask dispatch - do not share"),
    ]),
    # ---- Alder Ridge: same T4 model, no local timestamp report ----
    _v("v-AR-1", "loc-alder-ridge", "2026-08-03", "tech-rosa", "Routine cabinet inspection", [
        _n("AR-01", "status screen backlight dim, bumped brightness setting",
           "Telemetry display backlight was dim; brightness setting raised and readable in daylight.",
           "AR-TEL-1"),
        _n("AR-02", "rectifier module 2 reseated, alarm cleared",
           "Rectifier shelf module two was reseated and its alarm cleared.", "AR-REC-1"),
    ]),
    _v("v-AR-2", "loc-alder-ridge", "2026-11-06", "tech-malik", "Battery and display follow-up", [
        _n("AR-03", "batt terminals torqued, one lug had light corrosion, cleaned",
           "Battery string terminals re-torqued; light corrosion cleaned from one lug.", "AR-BAT-1"),
        _n("AR-04", "display door gasket loose, pressed back in",
           "Telemetry display door gasket had come loose; reseated and the door now seals.", "AR-TEL-1"),
        _p("left my torque wrench in the truck last time, check kit"),
    ]),
    # ---- Copper Bend: same symptom words on a different display model (the trap) ----
    _v("v-CB-1", "loc-copper-bend", "2026-09-22", "tech-malik", "Post-brownout check", [
        _n("CB-01", "rectifier shelf breaker tripped in brownout, reset",
           "Rectifier shelf breaker had tripped during a brownout; reset and load restored.", "CB-REC-1"),
        _n("CB-02", "old T2 screen had stale timestamp after brownout, had to set clock by hand",
           "The older telemetry display showed a stale status timestamp after a brownout; its clock "
           "had to be set by hand.",
           "CB-TEL-1", issue="iss-stale-timestamp", issue_rel="REPORTS"),
    ]),
    # ---- Maple Hollow: two incompatible approved observations, unresolved ----
    _v("v-MH-1", "loc-maple-hollow", "2026-08-27", "tech-malik", "Rectifier noise report", [
        _n("MH-01", "cooler thermostat reads 2 deg low vs handheld",
           "Cabinet cooler thermostat read two degrees lower than a handheld reference.", "MH-COL-1"),
        _n("MH-02", "rect fan never stops, vendor sheet says thats normal for this shelf",
           "The rectifier shelf fan runs continuously; this is normal behaviour for this shelf.",
           "MH-REC-1", issue="iss-rectifier-fan", issue_rel="REPORTS"),
    ]),
    _v("v-MH-2", "loc-maple-hollow", "2026-11-03", "tech-rosa", "Rectifier follow-up", [
        _n("MH-03", "fan should cycle w/ load. nonstop = temp sensor dead imo",
           "The rectifier shelf fan should cycle with load; continuous running indicates a failed "
           "temperature sensor.",
           "MH-REC-1", issue="iss-rectifier-fan", issue_rel="REPORTS", conflicts="MH-02",
           reviewer="rev-jonah"),
        _n("MH-04", "genset controller weekly self-test log complete",
           "Standby generator controller self-test log was complete for the past eight weeks.",
           "MH-GEN-1"),
    ]),
]
