"""Refresh the bundled settlement index from the open GeoNames country archive."""

import argparse
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen

from custom_components.yandex_transport_plus.settlements import (
    INDEX,
    SOURCE,
    build_index,
    local_names,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of GeoNames RU.zip")
    args = parser.parse_args()
    if args.archive:
        data = build_index(args.archive)
    else:
        with urlopen(SOURCE, timeout=45) as response:
            if response.url != SOURCE:
                raise ValueError("Unexpected redirect")
            raw = response.read(32_000_001)
        if len(raw) > 32_000_000:
            raise ValueError("Unexpected GeoNames download size")
        data = build_index(BytesIO(raw))
    temporary = INDEX.with_suffix(".tmp")
    temporary.write_bytes(data)
    temporary.replace(INDEX)
    print(f"{len(local_names())} unique names, {len(data)} bytes")


if __name__ == "__main__":
    main()
