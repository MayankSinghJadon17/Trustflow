"""
api_bridge.py
Converts real TBO Hotel and TekTravels Air API responses
into governance engine events, so live API data flows
through all 6 risk layers.
"""
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional


def hotel_search_to_events(
    hotel_results: List[Dict],
    agency_id: str,
    region: str = "EMEA",
    currency: str = "USD",
    payment_id: Optional[str] = None,
    device_id: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> List[Dict]:
    """
    Convert TBO Hotel search results into BOOK_ATTEMPT governance events.
    Each room option in each hotel becomes one event.
    """
    events = []
    base_time = datetime.utcnow() - timedelta(hours=len(hotel_results))
    pid = payment_id or f"PAY-{uuid.uuid4().hex[:8].upper()}"
    did = device_id  or f"DEV-{uuid.uuid4().hex[:6].upper()}"
    ip  = ip_address or "185.10.20.30"

    for i, hotel in enumerate(hotel_results):
        rooms = hotel.get("Rooms", [])
        if not rooms:
            # Still create an event even with no room data
            rooms = [{"TotalFare": 0, "IsRefundable": False,
                      "BookingCode": "", "Name": "Unknown"}]

        for room in rooms:
            fare        = float(room.get("TotalFare", 0))
            is_refund   = bool(room.get("IsRefundable", False))
            booking_code = room.get("BookingCode", "")

            # Estimate lead time from booking code or default
            lead_time = _extract_lead_time(booking_code)

            event_time = base_time + timedelta(minutes=i * 15)

            events.append({
                "agency_id":      agency_id,
                "timestamp":      event_time,
                "event_type":     "BOOK_ATTEMPT",
                "amount":         round(fare, 2),
                "currency":       currency,
                "lead_time_days": lead_time,
                "is_refundable":  is_refund,
                "device_id":      did,
                "ip_address":     ip,
                "region":         region,
                "payment_id":     pid,
                "scenario":       "live_hotel",
                # Extra context for display
                "_meta": {
                    "hotel_code": hotel.get("HotelCode", ""),
                    "hotel_name": hotel.get("HotelName", ""),
                    "room_name":  room.get("Name", ""),
                    "star_rating": hotel.get("StarRating", 0),
                    "booking_code": booking_code,
                }
            })

    return events


def flight_search_to_events(
    flight_results: List[Dict],
    agency_id: str,
    region: str = "APAC",
    currency: str = "INR",
    payment_id: Optional[str] = None,
    device_id: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> List[Dict]:
    """
    Convert TekTravels Air search results into BOOK_ATTEMPT governance events.
    Each flight result becomes one event.
    """
    events = []
    base_time = datetime.utcnow() - timedelta(hours=len(flight_results))
    pid = payment_id or f"PAY-{uuid.uuid4().hex[:8].upper()}"
    did = device_id  or f"DEV-{uuid.uuid4().hex[:6].upper()}"
    ip  = ip_address or "103.20.40.50"

    for i, flight in enumerate(flight_results):
        fare     = flight.get("Fare", {})
        total    = float(fare.get("TotalFare", 0))
        is_ref   = bool(flight.get("IsRefundable", False))
        segments = flight.get("Segments", [[{}]])
        first_seg = segments[0][0] if segments and segments[0] else {}
        dep_time  = first_seg.get("Origin", {}).get("DepTime", "")
        lead_time = _calc_lead_time(dep_time)

        event_time = base_time + timedelta(minutes=i * 10)

        events.append({
            "agency_id":      agency_id,
            "timestamp":      event_time,
            "event_type":     "BOOK_ATTEMPT",
            "amount":         round(total, 2),
            "currency":       fare.get("Currency", currency),
            "lead_time_days": lead_time,
            "is_refundable":  is_ref,
            "device_id":      did,
            "ip_address":     ip,
            "region":         region,
            "payment_id":     pid,
            "scenario":       "live_flight",
            # Extra context
            "_meta": {
                "result_index":      flight.get("ResultIndex", ""),
                "validating_airline": flight.get("ValidatingAirline", ""),
                "flight_number":     first_seg.get("Airline", {}).get("FlightNumber", ""),
                "origin":            first_seg.get("Origin", {}).get("Airport", {}).get("AirportCode", ""),
                "destination":       first_seg.get("Destination", {}).get("Airport", {}).get("AirportCode", ""),
                "departure":         dep_time[:16] if dep_time else "",
                "base_fare":         fare.get("BaseFare", 0),
                "tax":               fare.get("Tax", 0),
                "seats_left":        first_seg.get("AvailableSeat", "N/A"),
            }
        })

    return events


def build_agency_profile(
    agency_id: str,
    name: str = "Live Demo Agency",
    region: str = "EMEA",
    credit_limit: float = 200_000,
    currency: str = "USD",
) -> Dict:
    """Build a minimal agency profile for governance engine registration."""
    return {
        "agency_id":    agency_id,
        "name":         name,
        "scenario":     "live",
        "region":       region,
        "created_at":   datetime.utcnow() - timedelta(days=180),
        "credit_limit": credit_limit,
        "currency":     currency,
    }


def _extract_lead_time(booking_code: str) -> int:
    """
    TBO BookingCode format: HotelCode!TB!Nights!TB!UUID
    Extract nights as a proxy for lead time.
    """
    try:
        parts = booking_code.split("!TB!")
        if len(parts) >= 3:
            return max(1, int(parts[2]))
    except Exception:
        pass
    return 7  # default


def _calc_lead_time(dep_time_str: str) -> int:
    """Calculate days between now and departure."""
    if not dep_time_str:
        return 7
    try:
        dep = datetime.fromisoformat(dep_time_str[:19])
        delta = (dep - datetime.utcnow()).days
        return max(0, delta)
    except Exception:
        return 7
