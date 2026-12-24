"""KB-009: sensor replacement and calibration (PDF, engineering).

The last section on page 3 ("Calibration schedule") is the one a held-out paragraph about the
sensor calibration interval is appended to later. It states no interval, and page 3 keeps well
over ten spare lines so that the appended paragraph does not push the page over.
"""

from __future__ import annotations

from corpus.spec import Bullets, DocSpec, Fact, Heading, PageBreak, Para

K9_DRIFT = Fact(
    "F-KB009-01",
    "Replace a load sensor when its reading differs from the reference probe by more than 1 "
    "degree after a repeat check.",
)
K9_PAIR = Fact(
    "F-KB009-02",
    "A replaced sensor is paired to its trailer in Kestrel Fleet Telemetry before the trailer "
    "returns to service.",
)
K9_ICE = Fact(
    "F-KB009-03",
    "Calibrate a new sensor against the reference probe in an ice bath before it is fitted.",
)
K9_REGISTER = Fact(
    "F-KB009-04",
    "Engineers record the sensor serial number, the reference probe serial number and the "
    "result in the sensor register.",
)
K9_DOOR = Fact(
    "F-KB009-05",
    "The door sensor is a magnetic contact that reports open when the magnet moves away from "
    "the switch.",
)
K9_PROBE = Fact(
    "F-KB009-06",
    "The reference probe must carry a valid certificate from the metrology lab.",
)

KB009 = DocSpec(
    doc_id="KB-009",
    title="Sensor Replacement and Calibration",
    fmt="pdf",
    acl=("engineering",),
    family="sensor-maintenance",
    version="1.5",
    status="current",
    effective_from="2025-06-01",
    owner="Telemetry Engineering",
    review_due="2026-06-01",
    traps=("heldout-calibration-interval",),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This guide is for telemetry engineers and fleet maintenance staff who replace or "
            "calibrate sensors on Kestrel reefer trailers. It covers the sensors that Kestrel "
            "Fleet Telemetry reads: load sensors, the return-air sensor and the door sensors. It "
            "does not cover the cooling unit controller, which is serviced by the unit supplier."
        ),
        Heading(1, "Sensor types"),
        Heading(2, "Load sensors"),
        Para(
            "A load sensor is a temperature probe on a lead that is clipped inside the load "
            "space. A trailer carries two or more of them. The quality team relies on these "
            "probes to decide whether product stayed within its limit, so their readings must be "
            "trusted."
        ),
        Heading(2, "Return-air sensor"),
        Para(
            "The return-air sensor sits in the airflow that returns to the cooling unit. It "
            "reacts faster than the load sensors and is used to see what the unit is doing. It "
            "is not used to judge product temperature."
        ),
        Heading(2, "Door sensors"),
        Para(
            f"{K9_DOOR.sentence} Each rear door has one. A loose magnet, a bent bracket or a "
            "wire that has rubbed through can make the sensor report a door state that is not "
            "true, and a false door-open state produces alarms with no cause on site.",
            facts=(K9_DOOR,),
        ),
        PageBreak(),
        Heading(1, "When to replace a sensor"),
        Para(
            f"{K9_DRIFT.sentence} The repeat check is made after the sensor has been in the ice "
            "bath for long enough to settle. A single odd reading is not a reason to replace a "
            "sensor, because a sensor can read oddly for a moment when a door has just been "
            "opened.",
            facts=(K9_DRIFT,),
        ),
        Bullets(
            (
                "A sensor that reports no value is replaced at the next service visit.",
                "A sensor with a cut, crushed or corroded lead is replaced on sight.",
                "A door sensor that reports the wrong state with the door in a known position is "
                "adjusted first and replaced if the fault returns.",
                "A sensor that has been dropped or immersed in water is replaced even if it "
                "still reads.",
            )
        ),
        Heading(1, "Tools and parts"),
        Bullets(
            (
                "A certified reference probe and its reader.",
                "A bucket, crushed ice and clean water for the ice bath.",
                "Spare load sensors, return-air sensors and door sensor kits from the store.",
                "Cable ties, clips and heat-shrink sleeves for the leads.",
                "A laptop with the Kestrel Fleet Telemetry service tool.",
            )
        ),
        Heading(1, "Replacement steps"),
        Heading(2, "Before fitting"),
        Para(
            f"{K9_ICE.sentence} {K9_PROBE.sentence} A probe whose certificate has lapsed must be "
            "returned to the lab, and any calibration made with it must be repeated.",
            facts=(K9_ICE, K9_PROBE),
        ),
        Heading(2, "Fitting"),
        Bullets(
            (
                "Switch the unit off and disconnect the sensor lead from the controller.",
                "Fit the new sensor in the same position as the old one and route the lead "
                "along the existing clips.",
                "Switch the unit on and check that the new sensor reports a value in the "
                "controller.",
                f"{K9_PAIR.sentence} Check the new reading against the load space.",
            ),
            facts=(K9_PAIR,),
        ),
        Heading(2, "Records"),
        Para(
            f"{K9_REGISTER.sentence} The register entry names the engineer, the trailer and the "
            "date. A sensor that is not in the register is not trusted by the quality team, "
            "and its readings are marked for review.",
            facts=(K9_REGISTER,),
        ),
        PageBreak(),
        Heading(1, "Calibration"),
        Para(
            "Calibration compares a sensor with a reference probe at a known temperature. The "
            "most common reference is the ice bath, which gives a stable point that every depot "
            "can make. A sensor that agrees with the reference within tolerance is left as it "
            "is. A sensor that does not agree is adjusted in the controller or replaced."
        ),
        Para(
            "The engineer stirs the ice bath, waits for the reference probe to settle, reads "
            "the sensor and the reference probe together and writes both values in the register. "
            "The engineer repeats the reading once. Two readings that disagree with each other "
            "mean the bath was not settled, and the test starts again."
        ),
        Heading(2, "Tolerance and adjustment"),
        Para(
            "Each sensor type has a tolerance in the sensor register. An engineer who finds a "
            "sensor outside its tolerance first checks the lead and the connector, because a "
            "poor connection can look like drift. If the connection is good, the engineer "
            "adjusts the offset in the controller and repeats the test. A sensor that cannot be "
            "brought inside its tolerance by adjustment is replaced and sent back to the store "
            "for scrap."
        ),
        Heading(2, "Safety"),
        Para(
            "Switch the unit off before touching any lead. Wear gloves when working in a cold "
            "load space and do not work alone in a frozen trailer. Keep the reference probe "
            "away from water that is not part of the test."
        ),
        Heading(1, "Calibration schedule"),
        Para(
            "Sensors are calibrated on a schedule that the telemetry engineering team keeps. "
            "The schedule is part of the sensor register, and each sensor shows the date of its "
            "last calibration and the date of the next one. A sensor that is past its date is "
            "marked for review in Kestrel Fleet Telemetry."
        ),
    ),
)

DOCS = [KB009]
