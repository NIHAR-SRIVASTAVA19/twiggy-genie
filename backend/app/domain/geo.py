"""Cities, delivery localities and the travel-time model."""

import math
from typing import NamedTuple

from app.domain.errors import DomainError

ROAD_FACTOR = 1.3  # roads are longer than the straight line between two points
RIDER_KMPH = 25.0
CITY_CENTRE = "City centre"


class Point(NamedTuple):
    lat: float
    lng: float


LOCALITIES: dict[str, dict[str, Point]] = {
    "Bengaluru": {
        CITY_CENTRE: Point(12.9716, 77.5946),
        "Koramangala": Point(12.9352, 77.6245),
        "Indiranagar": Point(12.9784, 77.6408),
        "HSR Layout": Point(12.9116, 77.6389),
    },
    "Mumbai": {
        CITY_CENTRE: Point(19.0760, 72.8777),
        "Bandra West": Point(19.0596, 72.8295),
        "Andheri East": Point(19.1155, 72.8727),
        "Powai": Point(19.1176, 72.9060),
    },
    "Delhi": {
        CITY_CENTRE: Point(28.6139, 77.2090),
        "Connaught Place": Point(28.6315, 77.2167),
        "Hauz Khas": Point(28.5494, 77.2001),
        "Karol Bagh": Point(28.6514, 77.1907),
    },
    "Hyderabad": {
        CITY_CENTRE: Point(17.3850, 78.4867),
        "Banjara Hills": Point(17.4126, 78.4482),
        "HITEC City": Point(17.4435, 78.3772),
        "Secunderabad": Point(17.4399, 78.4983),
    },
    "Chennai": {
        CITY_CENTRE: Point(13.0827, 80.2707),
        "T Nagar": Point(13.0418, 80.2341),
        "Adyar": Point(13.0012, 80.2565),
        "Anna Nagar": Point(13.0850, 80.2101),
    },
    "Pune": {
        CITY_CENTRE: Point(18.5204, 73.8567),
        "Koregaon Park": Point(18.5362, 73.8940),
        "Kothrud": Point(18.5074, 73.8077),
        "Viman Nagar": Point(18.5679, 73.9143),
    },
}

_CITY_ALIASES = {"bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi", "madras": "Chennai"}


def normalise_city(value: str) -> str:
    key = value.strip().lower()
    by_name = {city.lower(): city for city in LOCALITIES}
    city = by_name.get(key) or _CITY_ALIASES.get(key)
    if city is None:
        raise DomainError("UNKNOWN_CITY", f"Twiggy delivers in {', '.join(LOCALITIES)}.", status=422)
    return city


def locate(city: str, locality: str) -> Point:
    point = LOCALITIES[city].get(locality)
    if point is None:
        options = ", ".join(LOCALITIES[city])
        raise DomainError("UNKNOWN_LOCALITY", f"Choose a locality in {city}: {options}.", status=422)
    return point


def distance_km(a: Point, b: Point) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def travel_minutes(a: Point, b: Point) -> int:
    return max(1, math.ceil(distance_km(a, b) * ROAD_FACTOR / RIDER_KMPH * 60))
