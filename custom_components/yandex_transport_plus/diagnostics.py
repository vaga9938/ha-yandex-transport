"""Redacted integration diagnostics."""

from .parser import PARSER_VERSION


async def async_get_config_entry_diagnostics(hass, entry):
    stops = []
    for subentry in entry.get_subentries_of_type("stop"):
        coordinator = getattr(entry, "runtime_data", {}).get(subentry.subentry_id)
        data = coordinator.data if coordinator else None
        stops.append(
            {
                "all_routes": subentry.data.get("all_routes", False),
                "interval_seconds": coordinator.interval if coordinator else None,
                "request_status": coordinator.request_status if coordinator else "inactive",
                "selected_routes": len(
                    coordinator.route_labels if coordinator else subentry.data["routes"]
                ),
                "available": bool(data and coordinator.last_update_success),
                "stale": coordinator.stale if coordinator else None,
                "consecutive_failures": coordinator.failures if coordinator else None,
                "last_success": data.fetched_at.isoformat() if data else None,
                "source_time": data.observed_at.isoformat() if data else None,
                "transport_types": sorted({route.transport_type for route in data.routes})
                if data
                else [],
            }
        )
    return {"parser_version": PARSER_VERSION, "stop_count": len(stops), "stops": stops}
