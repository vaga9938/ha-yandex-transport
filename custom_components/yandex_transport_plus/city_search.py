"""Local prefix search. The presence of a city name does not imply transport coverage."""

from .city_names import CITY_POPULATION, HOMONYMS
from .settlements import local_names


def normalize_city(value):
    return "".join(char for char in value.casefold().replace("ё", "е") if char.isalnum())


def find_cities(prefix, known_names, settlements=None):
    prefix = normalize_city(prefix)
    if not prefix:
        return {}
    places = dict(local_names() if settlements is None else settlements)
    places.update(CITY_POPULATION)
    for name in known_names:
        places.setdefault(name, 0)
    candidates = [name for name in places if normalize_city(name).startswith(prefix)]
    candidates.sort(key=lambda name: (-places[name], name))
    matches = {}
    for name in candidates[:200]:
        regions = HOMONYMS.get(name, ())
        if regions:
            for region in regions:
                matches[f"{name} · {region}"] = name
        else:
            matches[name] = name
    return matches


def city_options(cities, language):
    """Keep verified city IDs stable and include other cities by name."""
    known = {city["ru"]: key for key, city in cities.items()}
    options = {}
    for name in sorted(CITY_POPULATION, key=lambda city: -CITY_POPULATION[city]):
        if name in known:
            key = known[name]
            options[key] = cities[key][language]
        elif name in HOMONYMS:
            for region in HOMONYMS[name]:
                label = f"{name} · {region}"
                options[label] = label
        else:
            options[name] = name
    return options
