"""GeoNames RU populated places. Attribution and update instructions are in README."""

import gzip
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

SOURCE = "https://download.geonames.org/export/dump/RU.zip"
INDEX = Path(__file__).with_name("settlements.txt.gz")
PLACES = {"PPL", "PPLA", "PPLA2", "PPLA3", "PPLA4", "PPLC", "PPLH", "PPLL", "PPLS"}
CYRILLIC = re.compile(r"[А-Яа-яЁё][А-Яа-яЁё0-9 .’'()-]*")


def build_index(archive):
    """Keep place names only. Skip abandoned places, neighbourhoods and historic aliases."""
    names = {}
    with ZipFile(archive) as source:
        info = source.getinfo("RU.txt")
        if info.file_size > 200_000_000:
            raise ValueError("Unexpected GeoNames archive size")
        with source.open("RU.txt") as rows:
            for row in rows:
                fields = row.decode("utf-8").split("\t")
                if len(fields) != 19 or fields[6] != "P" or fields[7] not in PLACES:
                    continue
                candidates = [fields[1], *fields[3].split(",")]
                name = next((s for s in candidates if CYRILLIC.fullmatch(s)), None)
                if name:
                    names[name] = max(names.get(name, 0), int(fields[14] or 0))
    if not names:
        raise ValueError("Missing settlement names")
    lines = (f"{name}\t{names[name]}" for name in sorted(names))
    timestamp = int(datetime(*info.date_time, tzinfo=UTC).timestamp())
    return gzip.compress("\n".join(lines).encode(), mtime=timestamp)


def index_date():
    with gzip.open(INDEX) as stream:
        stream.read(1)
        return datetime.fromtimestamp(stream.mtime, UTC)


@lru_cache(maxsize=1)
def local_names():
    return read_index(INDEX.read_bytes())


def read_index(data):
    rows = gzip.decompress(data).decode().splitlines()
    return {name: int(population) for name, population in (row.split("\t") for row in rows)}
