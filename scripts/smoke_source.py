"""Opt-in, low-frequency source smoke test; never run from CI."""

import argparse
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, build_opener

from custom_components.yandex_transport_plus.parser import _read_stop, parse_reference, parse_stop


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _write_fixture(html, snapshot, directory):
    if not re.fullmatch(r"[a-z0-9-]+", snapshot.region):
        raise ValueError("Invalid fixture region")
    original = _read_stop(html)
    sample = {
        "id": "stop__123456",
        "name": "Anonymous stop",
        "region": {"seoname": snapshot.region},
        "currentTime": original["currentTime"],
        "transports": [],
    }
    line_ids = {}
    thread_ids = {}
    for transport in original["transports"]:
        line_id = line_ids.setdefault(str(transport["lineId"]), str(len(line_ids) + 1))
        line = {
            "lineId": line_id,
            "type": transport["type"],
            "name": transport["name"],
            "threads": [],
        }
        for thread in transport["threads"]:
            key = (str(transport["lineId"]), str(thread["threadId"]))
            thread_id = thread_ids.setdefault(key, str(len(thread_ids) + 1))
            essential = [
                {"name": "Anonymous destination", "info": {"lastStop": True}}
                for item in thread.get("EssentialStops", [])
                if item.get("info", {}).get("lastStop")
            ]
            events = []
            for event in thread["BriefSchedule"]["Events"]:
                events.append(
                    {
                        kind: {k: event[kind][k] for k in ("value", "tzOffset") if k in event[kind]}
                        for kind in ("Scheduled", "Estimated")
                        if event.get(kind)
                    }
                )
            line["threads"].append(
                {
                    "threadId": thread_id,
                    "EssentialStops": essential,
                    "BriefSchedule": {"Events": events},
                }
            )
        sample["transports"].append(line)
    directory.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"config": {"masstransitStop": sample}}, ensure_ascii=False)
    (directory / f"{snapshot.region}.html").write_text(
        f"<script>{payload}</script>", encoding="utf-8"
    )


def main(urls, fixtures=None):
    opener = build_opener(NoRedirect())
    for index, url in enumerate(urls):
        if index:
            time.sleep(15)
        ref = parse_reference(url)
        try:
            with opener.open(ref.url, timeout=20) as response:
                raw = response.read(4_000_001)
                if len(raw) > 4_000_000:
                    raise ValueError("Response too large")
            html = raw.decode("utf-8")
            snapshot = parse_stop(html, ref, datetime.now(UTC))
        except (HTTPError, OSError, ValueError) as err:
            print(f"Stopped at {ref.url}: {type(err).__name__}: {err}")
            return 1
        types = sorted({route.transport_type for route in snapshot.routes})
        print(
            f"{ref.url} | {snapshot.name} | {snapshot.region} | "
            f"{len(snapshot.routes)} directions | {types}"
        )
        if fixtures is not None:
            _write_fixture(html, snapshot, fixtures)
    return 0


if __name__ == "__main__":
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("--fixtures", type=Path)
    arguments.add_argument("urls", nargs="+")
    args = arguments.parse_args()
    raise SystemExit(main(args.urls, args.fixtures))
