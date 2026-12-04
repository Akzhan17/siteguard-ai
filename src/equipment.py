from dataclasses import dataclass


@dataclass(frozen=True)
class Sensor:
    key: str
    label: str
    unit: str
    low: float | None
    high: float | None


# Illustrative limits, not manufacturer specifications.
SENSORS = (
    Sensor("temperature", "Engine temperature", "°C", None, 100),
    Sensor("oil_pressure", "Oil pressure", "bar", 2.0, 6.0),
    Sensor("vibration", "Vibration", "mm/s RMS", None, 7.0),
    Sensor("hydraulic_pressure", "Hydraulic pressure", "bar", 180, 300),
    Sensor("engine_hours", "Engine hours", "h", None, None),
)
SAMPLES = {
    "Crane": (88, 3.4, 3.1, 240, 1630),
    "Bulldozer": (105, 3.2, 5.8, 285, 2745),
    "Excavator": (96, 1.7, 8.1, 312, 3890),
}


def equipment_snapshot() -> list[dict]:
    units = []
    for machine, values in SAMPLES.items():
        readings = []
        for sensor, value in zip(SENSORS, values):
            flag = "Below limit" if sensor.low is not None and value < sensor.low else (
                "Above limit" if sensor.high is not None and value > sensor.high else None
            )
            readings.append({"sensor": sensor.label, "value": value, "unit": sensor.unit,
                             "minimum": sensor.low, "maximum": sensor.high, "flag": flag})
        anomalies = sum(reading["flag"] is not None for reading in readings)
        units.append({
            "equipment": machine, "source": "simulated", "readings": readings, "anomalies": anomalies,
            "status": "Service review" if anomalies >= 2 else "Watch" if anomalies else "Normal",
        })
    return units
