"""Capacity utilization calculations."""

from __future__ import annotations


def capacity_utilization(actual_payload_size: int, usable_capacity: int, carrier_size: int) -> dict:
    if usable_capacity < 0 or carrier_size < 0 or actual_payload_size < 0:
        raise ValueError("Sizes cannot be negative")
    if actual_payload_size > usable_capacity:
        raise ValueError("Payload exceeds usable capacity")
    return {
        "theoretical_or_usable_capacity": usable_capacity,
        "actual_payload_size": actual_payload_size,
        "remaining_capacity": usable_capacity - actual_payload_size,
        "capacity_utilization_percent": (100.0 * actual_payload_size / usable_capacity) if usable_capacity else 0.0,
        "payload_to_carrier_percent": (100.0 * actual_payload_size / carrier_size) if carrier_size else 0.0,
        "carrier_size": carrier_size,
    }
