"""Shared display labels for the stop flow and dynamically discovered sensors."""

from collections import Counter

_TRANSPORT_NAMES = {
    "ru": {
        "bus": "автобус",
        "minibus": "маршрутка",
        "trolleybus": "троллейбус",
        "tramway": "трамвай",
    },
    "en": {"bus": "bus", "minibus": "minibus", "trolleybus": "trolleybus", "tramway": "tram"},
}


def route_labels(routes, language):
    names = _TRANSPORT_NAMES.get(language, _TRANSPORT_NAMES["en"])
    labels = {
        route.id: " · ".join(
            part
            for part in (
                route.number,
                names.get(route.transport_type, route.transport_type),
                route.destination,
            )
            if part
        )
        for route in routes
    }
    counts = Counter(labels.values())
    return {
        key: f"{label} · {key}" if counts[label] > 1 else label for key, label in labels.items()
    }
