"""
TBO Hotel API Client
Matches all endpoints from the official Postman collection:
  Search, PreBook, Book, BookingDetail, BookingDetailsBasedOnDate,
  Cancel, CountryList, CityList, TBOHotelCodeList, HotelDetails
"""
import json
import uuid
import base64
import urllib.request
from typing import Any, Dict, List, Optional


class TBOClientError(Exception):
    pass


class TBOClient:
    BASE_URL = "http://api.tbotechnology.in/TBOHolidays_HotelAPI"

    def __init__(self, username: str = "", password: str = "", mock_mode: bool = True):
        self.username  = username
        self.password  = password
        self.mock_mode = mock_mode
        token = base64.b64encode(f"{username}:{password}".encode()).decode()
        self._auth_header = f"Basic {token}"

    # 1. Search
    def search(self, check_in, check_out, hotel_codes, guest_nationality="AE",
               pax_rooms=None, response_time=20.0, is_detailed=True,
               refundable=True, no_of_rooms=0, meal_type=0, order_by=0,
               star_rating=0, hotel_name=None):
        if pax_rooms is None:
            pax_rooms = [{"Adults": 1, "Children": 0, "ChildrenAges": [0]}]
        payload = {
            "CheckIn": check_in, "CheckOut": check_out,
            "HotelCodes": hotel_codes, "GuestNationality": guest_nationality,
            "PaxRooms": pax_rooms, "ResponseTime": response_time,
            "IsDetailedResponse": is_detailed,
            "Filters": {"Refundable": refundable, "NoOfRooms": no_of_rooms,
                        "MealType": meal_type, "OrderBy": order_by,
                        "StarRating": star_rating, "HotelName": hotel_name},
        }
        return self._mock_search(payload) if self.mock_mode else self._post("/search", payload)

    # 2. PreBook
    def prebook(self, booking_code, payment_mode="Limit"):
        payload = {"BookingCode": booking_code, "PaymentMode": payment_mode}
        if self.mock_mode:
            return {"Status": {"Code": 200, "Description": "Success"},
                    "BookingCode": booking_code, "IsPriceChanged": False,
                    "IsCancellationPolicyChanged": False,
                    "Fare": {"TotalFare": 164.65, "Currency": "USD"}}
        return self._post("/PreBook", payload)

    # 3. Book
    def book(self, booking_code, customer_details, client_reference_id,
             booking_reference_id, total_fare, email_id, phone_number,
             booking_type="Voucher", payment_mode="Limit"):
        payload = {
            "BookingCode": booking_code, "CustomerDetails": customer_details,
            "ClientReferenceId": client_reference_id,
            "BookingReferenceId": booking_reference_id,
            "TotalFare": total_fare, "EmailId": email_id,
            "PhoneNumber": phone_number, "BookingType": booking_type,
            "PaymentMode": payment_mode,
        }
        if self.mock_mode:
            conf = uuid.uuid4().hex[:6].upper()
            return {"Status": {"Code": 200}, "ConfirmationNumber": conf,
                    "BookingStatus": "Confirmed", "BookingRefNo": booking_reference_id}
        return self._post("/Book", payload)

    # 4. BookingDetail
    def booking_detail(self, confirmation_number=None, booking_reference_id=None,
                       payment_mode="Limit"):
        if not confirmation_number and not booking_reference_id:
            raise TBOClientError("Either ConfirmationNumber or BookingReferenceId required")
        payload = {"PaymentMode": payment_mode}
        if confirmation_number:
            payload["ConfirmationNumber"] = confirmation_number
        if booking_reference_id:
            payload["BookingReferenceId"] = booking_reference_id
        if self.mock_mode:
            return {"Status": {"Code": 200},
                    "ConfirmationNumber": confirmation_number or "MOCK01",
                    "BookingStatus": "Confirmed", "HotelName": "Grand Horizon Hotel",
                    "CheckIn": "2025-11-20", "CheckOut": "2025-11-24"}
        return self._post("/BookingDetail", payload)

    # 5. BookingDetailsBasedOnDate
    def booking_details_by_date(self, from_date, to_date):
        payload = {"FromDate": from_date, "ToDate": to_date}
        if self.mock_mode:
            return {"Status": {"Code": 200}, "BookingDetailsList": [
                {"ConfirmationNumber": "MOCK01", "BookingStatus": "Confirmed",
                 "TotalFare": 164.65, "HotelName": "Grand Horizon Hotel"}]}
        return self._post("/BookingDetailsBasedOnDate", payload, auth=True)

    # 6. Cancel
    def cancel(self, confirmation_number):
        payload = {"ConfirmationNumber": confirmation_number}
        if self.mock_mode:
            return {"Status": {"Code": 200}, "ConfirmationNumber": confirmation_number,
                    "CancellationStatus": "Cancelled"}
        return self._post("/Cancel", payload, auth=True)

    # 7. CountryList
    def country_list(self):
        if self.mock_mode:
            return {"Status": {"Code": 200}, "CountryList": [
                {"Code": "AE", "Name": "United Arab Emirates"},
                {"Code": "IN", "Name": "India"}, {"Code": "MV", "Name": "Maldives"}]}
        return self._get("/CountryList")

    # 8. CityList
    def city_list(self, country_code):
        payload = {"CountryCode": country_code}
        if self.mock_mode:
            return {"Status": {"Code": 200}, "CityList": [
                {"Code": "130543", "Name": "Dubai"}, {"Code": "130544", "Name": "Abu Dhabi"}]}
        return self._post("/CityList", payload)

    # 9. TBOHotelCodeList
    def hotel_code_list(self, city_code, is_detailed=True):
        payload = {"CityCode": city_code, "IsDetailedResponse": str(is_detailed).lower()}
        if self.mock_mode:
            return {"Status": {"Code": 200}, "Hotels": [
                {"HotelCode": "376565",  "HotelName": "Grand Horizon Hotel", "StarRating": 4},
                {"HotelCode": "1345318", "HotelName": "Blue Bay Suites",     "StarRating": 5},
                {"HotelCode": "1345320", "HotelName": "City Center Inn",     "StarRating": 3}]}
        return self._post("/TBOHotelCodeList", payload)

    # 10. HotelDetails
    def hotel_details(self, hotel_codes, language="EN"):
        payload = {"Hotelcodes": hotel_codes, "Language": language}
        if self.mock_mode:
            hotels = [{"HotelCode": c.strip(), "HotelName": f"Hotel {c.strip()}",
                       "StarRating": 4, "Address": "Mock Address",
                       "Amenities": ["WiFi", "Pool", "Gym"]}
                      for c in hotel_codes.split(",")]
            return {"Status": {"Code": 200}, "HotelDetails": hotels}
        return self._post("/Hoteldetails", payload)

    # HTTP helpers
    def _post(self, endpoint, payload, auth=False):
        headers = {"Content-Type": "application/json"}
        if auth or self.username:
            headers["Authorization"] = self._auth_header
        req = urllib.request.Request(
            self.BASE_URL + endpoint, json.dumps(payload).encode(), headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        except Exception as e:
            raise TBOClientError(f"TBO API error [{endpoint}]: {e}")

    def _get(self, endpoint):
        headers = {"Authorization": self._auth_header} if self.username else {}
        req = urllib.request.Request(self.BASE_URL + endpoint, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        except Exception as e:
            raise TBOClientError(f"TBO API error [{endpoint}]: {e}")

    def _mock_search(self, p):
        return {"Status": {"Code": 200}, "HotelResult": [
            {"HotelCode": "376565", "HotelName": "Grand Horizon Hotel", "StarRating": 4,
             "Rooms": [{"Name": "Deluxe King", "TotalFare": 164.65, "Currency": "USD",
                        "IsRefundable": True, "BookingCode": f"376565!TB!3!TB!{uuid.uuid4()}"}]},
            {"HotelCode": "1345318", "HotelName": "Blue Bay Suites", "StarRating": 5,
             "Rooms": [{"Name": "Ocean Suite", "TotalFare": 310.00, "Currency": "USD",
                        "IsRefundable": False, "BookingCode": f"1345318!TB!3!TB!{uuid.uuid4()}"}]},
        ]}

    @staticmethod
    def build_customer_details(title, first_name, last_name, guest_type="Adult"):
        return [{"CustomerNames": [{"Title": title, "FirstName": first_name,
                                    "LastName": last_name, "Type": guest_type}]}]
