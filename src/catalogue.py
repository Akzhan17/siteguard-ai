"""Source-checked public catalogue. Geographic evidence is tracked separately."""
CITY_CENTER = {"lat": 44.84607569, "lon": 65.5043876}
CITY_SOURCE = "https://geonames.nga.mil/geon-ags/rest/services/RESEARCH/GIS_OUTPUT/MapServer/0/2162047"
NOVEMBER_VISIT = "https://www.gov.kz/org/kyzylorda/press/news/details/1325853?lang=ru"

_ENTRIES = (
    ("hospital", "Healthcare", "300-bed multidisciplinary hospital", "300 төсектік көпбейінді аурухана",
     "Многопрофильная больница на 300 коек", "Left-bank hospital with oncology and outpatient facilities.",
     NOVEMBER_VISIT, "2026-11-09", "ТОО «Мелиоратор»"),
    ("clinic-5", "Healthcare", "City Outpatient Clinic No. 5", "№5 қалалық емхана",
     "Городская поликлиника №5", "Outpatient clinic construction reported in the Titov neighbourhood.",
     "https://www.gov.kz/org/kyzylorda/press/news/details/1332496?lang=ru", "2026-11-19", ""),
    ("presidential-library", "Public buildings", "Presidential Library", "Президенттік кітапхана",
     "Президентская библиотека", "Library in Presidential Park planned for a collection of 600,000 books.",
     NOVEMBER_VISIT, "2026-11-09", ""),
    ("drama-theatre", "Public buildings", "New Drama Theatre", "Жаңа драма театры",
     "Новый драматический театр", "New drama theatre reported in Presidential Park.",
     "https://www.gov.kz/org/kyzylorda/press/news/details/1267279?lang=ru", "2026-08-03", ""),
    ("rail-overpass", "Bridges", "Zhankozha Batyr Street railway overpass", "Жанқожа батыр көшесіндегі теміржол өткелі",
     "Железнодорожный путепровод по улице Жанкожа батыра", "Road overpass crossing the railway near Zhankozha Batyr Street.",
     NOVEMBER_VISIT, "2026-11-09", ""),
    ("bypass", "Roads", "Kyzylorda bypass road", "Қызылорда айналма жолы",
     "Объездная дорога Кызылорды", "New bypass works reported in the Kyzylorda–Aktobe direction.",
     "https://www.gov.kz/org/kyzylorda/press/news/details/1304512", "2026-10-05", "«Қыран»"),
    ("pedestrian-bridge", "Bridges", "Astana–Presidential Park pedestrian bridge", "Астана шағын ауданы мен Президент саябағы арасындағы жаяу жүргінші көпірі",
     "Пешеходный мост «Астана — Президентский парк»", "Pedestrian crossing over the Syr Darya connecting the Astana neighbourhood and Presidential Park.",
     "https://www.gov.kz/org/kyzylorda/press/news/details/1281980?lang=ru", "2026-08-28", "«Алем Курылыс»"),
)


def public_projects(language="en"):
    result = []
    for identifier, category, english, kazakh, russian, description, source, published, contractor in _ENTRIES:
        result.append({
            "id": f"public-{identifier}", "category": category,
            "name": {"kk": kazakh, "ru": russian}.get(language, english),
            "description": description, "source_url": source, "coordinates": None, "contractor": contractor,
            "status": "Unknown", "reported_status": "Under construction", "verification_status": "Unverified",
            "last_verified_at": None, "source_checked": "2026-12-05", "source_published": published,
        })
        if identifier == "rail-overpass":
            result[-1].update(reference_point=(44.853644, 65.509292), reference_source=
                "https://yandex.kz/maps/ru/21050/kyzylorda/geo/zhanqozha_batyr_koshesi/1531948965/",
                reference_label="Approximate street location")
        if identifier == "clinic-5":
            result[-1].update(reference_point=(44.878771, 65.455671), reference_source=
                "https://yandex.kz/maps/ru/21050/kyzylorda/house/YkwYcgJlT0IGQFpufXR2eXtkZA%3D%3D/",
                reference_label="Titov neighbourhood reference point")
    return result


def demo_projects():
    entries = (
        ("frame", "Demo · Residential frame", "Residential", "Under construction", "High", (44.8447, 65.4784)),
        ("clinic", "Demo · Clinic extension", "Healthcare", "Planned", "Medium", (44.8586, 65.5267)),
        ("yard", "Demo · Equipment yard", "Commercial", "Completed", "Low", (44.8253, 65.4989)),
    )
    return [
        dict(id=f"demo-{key}", name=name, category=category, status=status, demo_risk=level,
             coordinates=point, verification_status="Unverified", description="Fictional construction scenario.")
        for key, name, category, status, level, point in entries
    ]


def validate_geometry(geometry):
    """Accept a small WGS84 LineString or Polygon from an administrator."""
    from math import isfinite

    if not isinstance(geometry, dict):
        raise ValueError("Choose a GeoJSON LineString or Polygon.")
    if geometry.get("type") == "Feature":
        geometry = geometry.get("geometry") or {}
    if not isinstance(geometry, dict):
        raise ValueError("Choose a GeoJSON LineString or Polygon.")
    kind, coords = geometry.get("type"), geometry.get("coordinates")
    lines = coords if kind == "Polygon" else [coords] if kind == "LineString" else []
    if not isinstance(lines, list) or not 1 <= len(lines) <= 10:
        raise ValueError("Choose a GeoJSON LineString or Polygon.")
    for line in lines:
        if not isinstance(line, list) or not (4 if kind == "Polygon" else 2) <= len(line) <= 500:
            raise ValueError("The GeoJSON geometry has an unsupported point count.")
        if kind == "Polygon" and line[0] != line[-1]:
            raise ValueError("Close each GeoJSON polygon ring.")
        for point in line:
            if (not isinstance(point, list) or len(point) != 2
                    or any(type(value) not in (int, float) or not isfinite(value) for value in point)
                    or not -180 <= point[0] <= 180 or not -90 <= point[1] <= 90):
                raise ValueError("GeoJSON positions must contain valid longitude and latitude.")
    return {"type": kind, "coordinates": coords}
