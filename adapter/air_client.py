"""
TBO India Air API Client (TekTravels)
Base URL : https://api.tektravels.com
Auth     : POST /Authenticate/ValidateAgency  → returns TokenId

Endpoints implemented (matching Postman collection exactly):
  1.  authenticate()          → /Authenticate/ValidateAgency
  2.  search()                → /Search/
  3.  fare_quote()            → /FareQuote/
  4.  fare_rule()             → /FareRule/
  5.  ssr()                   → /SSR/
  6.  book()                  → /Booking/Book
  7.  ticket()                → /Booking/Ticket

Credentials (UAT / Hackathon):
  username = "Hackathon"
  password = "Hackathon@1234"
  end_user_ip = your server's IP
"""

import json
import uuid
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional


class AirClientError(Exception):
    pass


class AirClient:
    BASE_URL = "https://api.tektravels.com"

    # Journey types
    ONEWAY   = "1"
    RETURN   = "2"
    MULTICITY = "3"

    # Pax types
    ADULT  = 1
    CHILD  = 2
    INFANT = 3

    def __init__(
        self,
        username: str = "Hackathon",
        password: str = "Hackathon@1234",
        end_user_ip: str = "192.168.1.1",
        mock_mode: bool = True,
    ):
        self.username    = username
        self.password    = password
        self.end_user_ip = end_user_ip
        self.mock_mode   = mock_mode
        self._token_id   = None
        self._trace_id   = None

    # ── 1. Authentication ─────────────────────────────────────────────────────
    def authenticate(self) -> Dict:
        """
        POST /Authenticate/ValidateAgency
        Returns TokenId used in all subsequent calls.
        """
        payload = {
            "BookingMode": "API",
            "UserName":    self.username,
            "Password":    self.password,
            "IPAddress":   self.end_user_ip,
        }
        if self.mock_mode:
            self._token_id = f"MOCK-TOKEN-{uuid.uuid4().hex[:16].upper()}"
            return {
                "Response": {
                    "ResponseStatus": 1,
                    "Error": {"ErrorCode": 0, "ErrorMessage": ""},
                    "TokenId": self._token_id,
                    "Member": {"AgencyId": "9999", "AgencyName": "Hackathon Agency"},
                }
            }
        result = self._post("/Authenticate/ValidateAgency", payload)
        self._token_id = result.get("Response", {}).get("TokenId")
        return result

    def _ensure_token(self):
        if not self._token_id:
            self.authenticate()

    # ── 2. Search ─────────────────────────────────────────────────────────────
    def search(
        self,
        origin: str,
        destination: str,
        departure_date: str,               # "2025-11-20T00:00:00"
        adult_count: int = 1,
        child_count: int = 0,
        infant_count: int = 0,
        journey_type: str = "1",           # 1=Oneway, 2=Return, 3=MultiCity
        is_domestic: bool = True,
        return_date: Optional[str] = None, # Required for JourneyType=2
        preferred_airlines: Optional[List[str]] = None,
        sources: Optional[List[str]] = None,
        direct_flight: bool = False,
        one_stop: bool = False,
        preferred_arrival_time: Optional[str] = None,
    ) -> Dict:
        """
        POST /Search/
        Returns TraceId + list of ResultIndex values (one per fare option).
        """
        self._ensure_token()

        segments = [
            {
                "Origin":                  origin,
                "Destination":             destination,
                "FlightCabinClass":        "2",         # Economy
                "PreferredDepartureTime":  departure_date,
                "PreferredArrivalTime":    preferred_arrival_time or departure_date,
            }
        ]
        if journey_type == self.RETURN and return_date:
            segments.append({
                "Origin":                 destination,
                "Destination":            origin,
                "FlightCabinClass":       "2",
                "PreferredDepartureTime": return_date,
                "PreferredArrivalTime":   return_date,
            })

        payload = {
            "AdultCount":         str(adult_count),
            "ChildCount":         str(child_count),
            "InfantCount":        str(infant_count),
            "IsDomestic":         str(is_domestic).lower(),
            "BookingMode":        "5",
            "DirectFlight":       str(direct_flight).lower(),
            "OneStopFlight":      str(one_stop).lower(),
            "JourneyType":        journey_type,
            "EndUserIp":          self.end_user_ip,
            "TokenId":            self._token_id,
            "Segments":           segments,
        }
        if preferred_airlines:
            payload["PreferredAirlines"] = preferred_airlines
        if sources:
            payload["Sources"] = sources

        if self.mock_mode:
            self._trace_id = f"MOCK-TRACE-{uuid.uuid4().hex[:12].upper()}"
            return self._mock_search_result(origin, destination, departure_date, adult_count)

        result = self._post("/Search/", payload)
        self._trace_id = result.get("Response", {}).get("TraceId")
        return result

    # ── 3. FareQuote ─────────────────────────────────────────────────────────
    def fare_quote(self, result_index: str, trace_id: Optional[str] = None) -> Dict:
        """
        POST /FareQuote/
        Re-prices a specific flight before booking. Always call before Book.
        """
        self._ensure_token()
        payload = {
            "EndUserIp":   self.end_user_ip,
            "TraceId":     trace_id or self._trace_id,
            "TokenId":     self._token_id,
            "ResultIndex": result_index,
        }
        if self.mock_mode:
            return {
                "Response": {
                    "ResponseStatus": 1,
                    "TraceId": self._trace_id,
                    "Results": {
                        "ResultIndex": result_index,
                        "IsRefundable": True,
                        "Fare": {
                            "BaseFare":    4500.0,
                            "Tax":         900.0,
                            "TotalFare":   5400.0,
                            "Currency":    "INR",
                        },
                        "ValidatingAirline": "AI",
                        "LastTicketDate": (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S"),
                    }
                }
            }
        return self._post("/FareQuote/", payload)

    # ── 4. FareRule ───────────────────────────────────────────────────────────
    def fare_rule(self, result_index: str, trace_id: Optional[str] = None) -> Dict:
        """
        POST /FareRule/
        Returns cancellation / change penalty rules for a fare.
        """
        self._ensure_token()
        payload = {
            "EndUserIp":   self.end_user_ip,
            "TraceId":     trace_id or self._trace_id,
            "TokenId":     self._token_id,
            "ResultIndex": result_index,
        }
        if self.mock_mode:
            return {
                "Response": {
                    "ResponseStatus": 1,
                    "FareRules": [
                        {
                            "Origin":      "DEL",
                            "Destination": "BOM",
                            "Airline":     "AI",
                            "FareRestriction": "Non-refundable within 24h of departure. INR 3500 cancellation fee applies otherwise.",
                            "FareBasisCode": "YECO",
                        }
                    ]
                }
            }
        return self._post("/FareRule/", payload)

    # ── 5. SSR (Seat/Meal selection) ──────────────────────────────────────────
    def ssr(self, result_index: str, trace_id: Optional[str] = None) -> Dict:
        """
        POST /SSR/
        Returns available seats, meals, and baggage options.
        """
        self._ensure_token()
        payload = {
            "EndUserIp":   self.end_user_ip,
            "TraceId":     trace_id or self._trace_id,
            "TokenId":     self._token_id,
            "ResultIndex": result_index,
        }
        if self.mock_mode:
            return {
                "Response": {
                    "ResponseStatus": 1,
                    "SeatDynamic": [
                        {"RowNo": "12", "SeatNo": "12A", "SeatType": "Window", "SeatCode": "12A", "SeatFare": 500},
                        {"RowNo": "12", "SeatNo": "12B", "SeatType": "Middle", "SeatCode": "12B", "SeatFare": 200},
                    ],
                    "MealDynamic": [
                        {"Code": "VGML", "Description": "Vegetarian Meal",    "AirlineDescription": "VEG"},
                        {"Code": "LCML", "Description": "Low Calorie Meal",   "AirlineDescription": "LOW CAL"},
                        {"Code": "KSML", "Description": "Kosher Meal",        "AirlineDescription": "KOSHER"},
                    ],
                    "Baggage": [
                        {"Code": "15KG", "Description": "15 Kg", "Weight": 15, "Price": 1200},
                        {"Code": "20KG", "Description": "20 Kg", "Weight": 20, "Price": 1800},
                    ],
                }
            }
        return self._post("/SSR/", payload)

    # ── 6. Book ───────────────────────────────────────────────────────────────
    def book(
        self,
        result_index: str,
        segments_be: List[Dict],
        passengers: List[Dict],
        fare_be: Dict,
        fare_rules: Optional[List] = None,
        mini_fare_rules: Optional[List] = None,
        fare_classification: Optional[Dict] = None,
        validating_airline: str = "",
        last_ticket_date: str = "",
        trace_id: Optional[str] = None,
    ) -> Dict:
        """
        POST /Booking/Book
        Creates a PNR (hold booking). Call Ticket() to issue ticket.

        passengers: list of passenger dicts — use build_passenger() helper.
        segments_be: the Segments_BE from FareQuote response.
        fare_be: the Fare object from FareQuote response.
        """
        self._ensure_token()
        payload = {
            "ResultId": result_index,
            "Itinerary": {
                "AgencySalesRepresentative": 0,
                "IsHoldEligibleForLcc": False,
                "IsManual": False,
                "IssuancePCC": None,
                "FlightId": 0,
                "Segments_BE": segments_be,
                "Passenger": passengers,
                "Fare_BE": fare_be,
                "FareRules": fare_rules or [],
                "MiniFareRules": mini_fare_rules or [],
                "FareClassification": fare_classification or {},
                "ValidatingAirline": validating_airline,
                "LastTicketDate": last_ticket_date,
            },
            "EndUserIp": self.end_user_ip,
            "TraceId":   trace_id or self._trace_id,
            "TokenId":   self._token_id,
        }
        if self.mock_mode:
            pnr = uuid.uuid4().hex[:6].upper()
            return {
                "Response": {
                    "ResponseStatus": 1,
                    "PNR": pnr,
                    "BookingId": int(uuid.uuid4().int % 1_000_000),
                    "SSRDenied": False,
                    "SSRMessage": None,
                    "Status": 1,
                    "IsPriceChanged": False,
                    "IsTimeChanged": False,
                }
            }
        return self._post("/Booking/Book", payload)

    # ── 7. Ticket ─────────────────────────────────────────────────────────────
    def ticket(
        self,
        result_index: str,
        segments_be: List[Dict],
        passengers: List[Dict],
        fare_be: Dict,
        pnr: str = "",
        fare_rules: Optional[List] = None,
        mini_fare_rules: Optional[List] = None,
        fare_classification: Optional[Dict] = None,
        validating_airline: str = "",
        last_ticket_date: str = "",
        trace_id: Optional[str] = None,
    ) -> Dict:
        """
        POST /Booking/Ticket
        Issues the actual e-ticket. Use after Book() for GDS,
        or directly for LCC (no Book step needed).
        """
        self._ensure_token()
        payload = {
            "ResultId": result_index,
            "Itinerary": {
                "AgencySalesRepresentative": 0,
                "IsHoldEligibleForLcc": False,
                "IsManual": False,
                "IssuancePCC": None,
                "FlightId": 0,
                "Segments_BE": segments_be,
                "Passenger": passengers,
                "Fare_BE": fare_be,
                "FareRules": fare_rules or [],
                "MiniFareRules": mini_fare_rules or [],
                "FareClassification": fare_classification or {},
                "ValidatingAirline": validating_airline,
                "LastTicketDate": last_ticket_date,
                "PNR": pnr,
            },
            "EndUserIp": self.end_user_ip,
            "TraceId":   trace_id or self._trace_id,
            "TokenId":   self._token_id,
        }
        if self.mock_mode:
            return {
                "Response": {
                    "ResponseStatus": 1,
                    "PNR": pnr or uuid.uuid4().hex[:6].upper(),
                    "BookingId": int(uuid.uuid4().int % 1_000_000),
                    "Status": 2,          # 2 = Ticketed
                    "Ticket": [
                        {
                            "TicketId":     int(uuid.uuid4().int % 1_000_000),
                            "TicketNumber": f"098-{uuid.uuid4().int % 10_000_000_000:010d}",
                            "Status":       "Ticketed",
                        }
                    ],
                }
            }
        return self._post("/Booking/Ticket", payload)

    # ── Helpers ───────────────────────────────────────────────────────────────
    @staticmethod
    def build_passenger(
        first_name: str,
        last_name: str,
        title: str = "Mr",
        pax_type: int = 1,          # 1=Adult, 2=Child, 3=Infant
        dob: str = "1985-05-08T00:00:00",
        gender: int = 1,             # 1=Male, 2=Female
        mobile: str = "9999999999",
        mobile_country_code: str = "91",
        email: str = "guest@example.com",
        address: str = "India",
        nationality_code: str = "IN",
        passport_no: Optional[str] = None,
        passport_expiry: Optional[str] = None,
        meal: Optional[Dict] = None,
        seat: Optional[Dict] = None,
        baggage: Optional[List] = None,
        is_lead_pax: bool = True,
    ) -> Dict:
        """Build a passenger dict for Book/Ticket payload."""
        return {
            "PaxId":                      0,
            "Title":                      title,
            "FirstName":                  first_name,
            "LastName":                   last_name,
            "Mobile1":                    mobile,
            "Mobile1CountryCode":         mobile_country_code,
            "Mobile2":                    "-",
            "Mobile2CountryCode":         "",
            "IsLeadPax":                  is_lead_pax,
            "DateOfBirth":                dob,
            "Type":                       pax_type,
            "PassengerIdType":            0,
            "PassengerIdNo":              None,
            "PassengerIdExpiry":          "0001-01-01T00:00:00",
            "PassengerIdIssueDate":       "0001-01-01T00:00:00",
            "PassengerIdIssueCountryCode": None,
            "PassportNo":                 passport_no,
            "PassportIssueCountryCode":   None,
            "PassportIssueDate":          "0001-01-01T00:00:00",
            "PassportExpiry":             passport_expiry or "0001-01-01T00:00:00",
            "Nationality": {"CountryCode": nationality_code, "CountryName": "India"},
            "Country":     {"CountryCode": "IN", "CountryName": "India"},
            "City":        {"CountryCode": None, "CityCode": "DEL", "CityName": "Delhi"},
            "AddressLine1": address,
            "AddressLine2": "India",
            "Gender":       gender,
            "Email":        email,
            "Meal":         meal,
            "Seat":         seat,
            "Baggage":      baggage or [],
        }

    def _mock_search_result(self, origin, destination, departure_date, adult_count):
        self._trace_id = self._trace_id or f"MOCK-TRACE-{uuid.uuid4().hex[:12].upper()}"
        results = []
        airlines = [("AI", "Air India"), ("6E", "IndiGo"), ("SG", "SpiceJet")]
        for i, (code, name) in enumerate(airlines):
            result_index = f"OB{i+1}"
            dep_time = departure_date.replace("T00:00:00", f"T0{6+i*2}:00:00")
            arr_time = departure_date.replace("T00:00:00", f"T0{8+i*2}:30:00")
            results.append({
                "ResultIndex":       result_index,
                "IsRefundable":      i % 2 == 0,
                "ValidatingAirline": code,
                "Fare": {
                    "BaseFare":  3500 + i * 700,
                    "Tax":       800  + i * 100,
                    "TotalFare": 4300 + i * 800,
                    "Currency":  "INR",
                    "OfferedFare": 4300 + i * 800,
                },
                "Segments": [[{
                    "Airline":            {"AirlineCode": code, "AirlineName": name, "FlightNumber": f"{code}{1000+i*111}"},
                    "Origin":             {"Airport": {"AirportCode": origin, "CityName": origin}, "DepTime": dep_time},
                    "Destination":        {"Airport": {"AirportCode": destination, "CityName": destination}, "ArrTime": arr_time},
                    "Duration":           "2h 30m",
                    "Baggage":            "15 Kg",
                    "CabinBaggage":       "7 Kg",
                    "CabinClass":         2,
                    "AvailableSeat":       9,
                }]],
            })
        return {
            "Response": {
                "ResponseStatus": 1,
                "TraceId": self._trace_id,
                "Results": results,
            }
        }

    def _post(self, endpoint: str, payload: Dict) -> Dict:
        url = self.BASE_URL + endpoint
        data = json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"}
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            raise AirClientError(f"HTTP {e.code} on {endpoint}: {e.read().decode()}")
        except Exception as e:
            raise AirClientError(f"Air API error [{endpoint}]: {e}")
