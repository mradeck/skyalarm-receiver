"""Adapted from ifnull/dump3411 c558b33 (Daniel Smith, MIT, see LICENSE).
Only the Basic ID and Location payloads are used by SkyAlarm.
"""

import hashlib
import struct

# -- Constants -----------------------------------------------------------------

# Vendor-specific IE OUI for ASTM F3411 Wi-Fi Beacon transport
ASTM_OUI = bytes([0xFA, 0x0B, 0xBC])
ASTM_OUI_TYPE = 0x0D  # Remote ID app code

# French Direct Remote ID ("signalement électronique", arrêté of 27 December
# 2019). Its own vendor IE and a TLV payload, not ODID: see parse_frdid.
FRDID_OUI = bytes([0x6A, 0x5C, 0x35])
FRDID_OUI_TYPE = 0x01

# Parrot SA's OUI. Some Remote ID beacons carry the ASTM layout under it:
# OUI(3) + type(1) + send counter(1) + ODID Message Pack. The layout comes
# from Sky-Spy's receiver, not from a Parrot capture. Parrot uses this OUI
# for other vendor IEs too, so it only counts when a well-formed pack
# follows (see _is_message_pack). Unrelated to the French scheme's own OUI.
PARROT_OUI = bytes([0x90, 0x3A, 0xE6])

# Wi-Fi Alliance NAN OUI (action frames)
NAN_OUI = bytes([0x50, 0x6F, 0x9A])
NAN_OUI_TYPE = 0x13  # NAN

# ASTM F3411-22a Open Drone ID NAN Service ID
# First 6 bytes of SHA-256("org.opendroneid.remoteid")
# Consumer NAN (Apple AirDrop, Google Nearby Share, etc.) will never match this.
ODID_NAN_SERVICE_ID = hashlib.sha256(b"org.opendroneid.remoteid").digest()[:6]

ID_TYPE = {
    0: "None",
    1: "Serial Number (ANSI/CTA-2063-A)",
    2: "CAA Assigned",
    3: "UTM Assigned",
    4: "Specific Session ID",
}

UA_TYPE = {
    0: "None",
    1: "Aeroplane",
    2: "Helicopter/Multirotor",
    3: "Gyroplane",
    4: "Hybrid Lift",
    5: "Ornithopter",
    6: "Glider",
    7: "Kite",
    8: "Free Balloon",
    9: "Captive Balloon",
    10: "Airship",
    11: "Free Fall/Parachute",
    12: "Rocket",
    13: "Tethered Powered Aircraft",
    14: "Ground Obstacle",
    255: "Other",
}


def parse_basic_id(data: bytes) -> dict:
    if len(data) < 25:
        return {}
    id_type = (data[1] >> 4) & 0x0F
    ua_type = data[1] & 0x0F
    uas_id = data[2:22].rstrip(b"\x00").decode("ascii", errors="replace")
    return {
        "id_type": ID_TYPE.get(id_type, f"Unknown({id_type})"),
        "ua_type": UA_TYPE.get(ua_type, f"Unknown({ua_type})"),
        "id_type_raw": id_type,  # raw enum — consumed by Tracker.update_basic_id
        "ua_type_raw": ua_type,
        "uas_id": uas_id,
    }


def parse_location(data: bytes) -> dict:
    """Parse a Location/Vector message (msg type 0x1) per ASTM F3411 (25 bytes).

    byte 0:        msg_type<<4 | version    (caller has consumed)
    byte 1:        status flags
                     bit 0:    Speed Multiplier (0 = ×0.25 m/s, 1 = ×0.75 m/s + 63.75)
                     bit 1:    E/W Direction Segment (0 = 0-179°, 1 = 180-359°)
                     bit 2:    Height Type (0 = Above Takeoff, 1 = AGL)
                     bit 3:    reserved
                     bits 4-7: Operational Status
    byte 2:        Direction (uint8, 0-179°; add 180° if segment bit set)
    byte 3:        Speed Horizontal (uint8 × 0.25, or × 0.75 + 63.75 m/s)
    byte 4:        Speed Vertical (int8 × 0.5 m/s)
    bytes 5-8:     Latitude (int32 × 1e-7°)
    bytes 9-12:    Longitude (int32 × 1e-7°)
    bytes 13-14:   Pressure Altitude  (uint16 × 0.5 − 1000 m)
    bytes 15-16:   Geodetic Altitude  (uint16 × 0.5 − 1000 m)
    bytes 17-18:   Height (AGL/takeoff) (uint16 × 0.5 − 1000 m)
    byte 19+:      accuracies, timestamp, reserved — not decoded
    """
    if len(data) < 25:
        return {}

    speed_mult = data[1] & 0x01
    dir_segment = (data[1] >> 1) & 0x01
    height_type = (data[1] >> 2) & 0x01

    heading = float(data[2]) + (180.0 if dir_segment else 0.0)
    # Above 255 * 0.25 = 63.75 m/s the encoding switches to 0.75 m/s steps
    # offset by 63.75, so 254.25 m/s still fits in a uint8.
    speed = data[3] * 0.75 + 63.75 if speed_mult else data[3] * 0.25
    vspeed = struct.unpack_from("<b", data, 4)[0] * 0.5

    lat = struct.unpack_from("<i", data, 5)[0] * 1e-7
    lon = struct.unpack_from("<i", data, 9)[0] * 1e-7

    # Reject placeholder GPS broadcast before lock (e.g. DJI firmware transmits
    # lat>90 or lon>180 as a sentinel until GPS acquires).
    if abs(lat) > 90.0 or abs(lon) > 180.0:
        return {}

    geodetic_alt = struct.unpack_from("<H", data, 15)[0] * 0.5 - 1000.0
    height_m = struct.unpack_from("<H", data, 17)[0] * 0.5 - 1000.0

    result = {
        "latitude": round(lat, 7),
        "longitude": round(lon, 7),
        "ground_speed": round(speed, 2),
        "vertical_speed": round(vspeed, 2),
        "heading": round(heading, 1),
        "height_type": "AGL" if height_type == 1 else "Above Takeoff",
    }
    # uint16 value 0x0000 decodes to −1000.0 m, the ODID "unknown" sentinel.
    if geodetic_alt > -1000.0:
        result["altitude_geo"] = round(geodetic_alt, 1)
    if height_m > -1000.0:
        result["height_m"] = round(height_m, 1)
    return result


def _mac_str(b: bytes) -> str:
    return ":".join(f"{x:02x}" for x in b)


def _parse_dot11_mgmt(data: bytes) -> tuple[int, str, int] | None:
    """
    Parse an 802.11 management frame MAC header.

    Returns (subtype, addr2_mac_str, body_offset) or None if not a mgmt frame.
    addr2 is the transmitter (Source Address).
    Management frames have a fixed 24-byte MAC header.
    """
    if len(data) < 24:
        return None
    fc0 = data[0]
    frame_type = (fc0 >> 2) & 0x3
    frame_subtype = (fc0 >> 4) & 0xF
    if frame_type != 0:  # 0 = management
        return None
    addr2 = _mac_str(data[10:16])
    return frame_subtype, addr2, 24


def _is_message_pack(data: bytes) -> bool:
    """True if data starts with a structurally valid ODID Message Pack:
    type 0xF, 25-byte messages, 1-9 of them, all present."""
    if len(data) < 3 or (data[0] >> 4) != 0xF or data[1] != 25:
        return False
    count = data[2]
    return 1 <= count <= 9 and len(data) >= 3 + count * 25


def _extract_beacon_rid(body: bytes) -> bytes | None:
    """
    Walk 802.11 beacon Information Elements looking for the vendor-specific
    ASTM F3411 Remote ID payload (OUI FA:0B:BC, type 0x0D).

    Beacon frame body layout (after 24-byte MAC header):
      Fixed parameters: 8 (timestamp) + 2 (beacon interval) + 2 (capability) = 12 bytes
      Then: IE chain — tag(1) + length(1) + value(length)

    The vendor IE itself (after OUI + vendor_type) is laid out per the
    OpenDroneID Wi-Fi Beacon transport:
        OUI(3) + vendor_type=0x0D(1) + send_counter(1) + ODID_message(25..)
    Note the **send counter** byte sitting between vendor_type and the ODID
    message. Skipping only OUI+type (4 bytes) leaves the counter at the start
    of the returned payload, which the decoder then misreads as the ODID
    msg_type byte — every downstream field shifts by one and the uas_id grows
    leading control bytes. Strip the counter too.

    The same layout under Parrot's OUI (90:3A:E6) is accepted when a valid
    Message Pack follows; its type byte isn't checked, since its value
    isn't documented.

    Returns the ODID message (single message or Message Pack) or None.
    """
    offset = 12  # skip fixed parameters
    while offset + 2 <= len(body):
        tag_id = body[offset]
        tag_len = body[offset + 1]
        end = offset + 2 + tag_len
        if end > len(body):
            break
        if tag_id == 221:  # Vendor Specific IE
            info = body[offset + 2 : end]
            if len(info) >= 6 and info[:3] == ASTM_OUI and info[3] == ASTM_OUI_TYPE:
                return info[5:]  # OUI(3) + vendor_type(1) + counter(1)
            if len(info) >= 6 and info[:3] == PARROT_OUI and _is_message_pack(info[5:]):
                return info[5:]
        offset = end
    return None


def _extract_beacon_frdid(body: bytes) -> bytes | None:
    """
    Walk beacon IEs for the French Direct Remote ID vendor IE (OUI 6A:5C:35,
    type 0x01) and return its TLV payload. Unlike the ASTM element there is
    no send counter: the TLVs start straight after OUI(3) + type(1).
    """
    offset = 12  # skip fixed parameters
    while offset + 2 <= len(body):
        tag_id = body[offset]
        tag_len = body[offset + 1]
        end = offset + 2 + tag_len
        if end > len(body):
            break
        if tag_id == 221:
            info = body[offset + 2 : end]
            if len(info) > 4 and info[:3] == FRDID_OUI and info[3] == FRDID_OUI_TYPE:
                return info[4:]
        offset = end
    return None


def parse_frdid(data: bytes) -> dict | None:
    """
    Decode a French Direct Remote ID TLV payload.

    Each field is type(1) + length(1) + value, **big-endian** (ODID is
    little-endian). Types, per opendroneid-core-c's frdid_build:

      0x01  protocol version (uint8, 1)
      0x02  French ID (30 ASCII bytes: maker trigram + model + serial)
      0x03  ANSI/CTA-2063 serial number (ASCII, variable length)
      0x04  latitude          (int32 × 1e-5°)
      0x05  longitude         (int32 × 1e-5°)
      0x06  altitude, MSL     (int16, m)
      0x07  height above takeoff (int16, m)
      0x08  takeoff latitude  (int32 × 1e-5°)
      0x09  takeoff longitude (int32 × 1e-5°)
      0x0A  horizontal speed  (uint8, m/s)
      0x0B  true course       (uint16, degrees 0-359)

    Senders omit fields they don't have, so every key is optional. Returns
    None when a TLV overruns the payload or nothing identifies the drone,
    since a beacon we can't attribute is no use to the tracker.
    """
    fields: dict[int, bytes] = {}
    offset = 0
    while offset < len(data):
        if offset + 2 > len(data):
            return None
        t, n = data[offset], data[offset + 1]
        if offset + 2 + n > len(data):
            return None
        fields[t] = data[offset + 2 : offset + 2 + n]
        offset += 2 + n

    def text(t: int) -> str:
        return (
            fields.get(t, b"")
            .split(b"\0", 1)[0]
            .decode("ascii", errors="replace")
            .strip()
        )

    def num(t: int, fmt: str):
        v = fields.get(t)
        return (
            struct.unpack(fmt, v)[0]
            if v is not None and len(v) == struct.calcsize(fmt)
            else None
        )

    result: dict = {}
    french_id, serial = text(0x02), text(0x03)
    if french_id:
        result["french_id"] = french_id
    if serial:
        result["serial"] = serial
    if not result:
        return None

    lat, lon = num(0x04, ">i"), num(0x05, ">i")
    if (
        lat is not None
        and lon is not None
        and abs(lat) <= 9_000_000
        and abs(lon) <= 18_000_000
    ):
        result["latitude"] = round(lat * 1e-5, 5)
        result["longitude"] = round(lon * 1e-5, 5)
    alt, height = num(0x06, ">h"), num(0x07, ">h")
    if alt is not None:
        result["altitude_geo"] = float(alt)
    if height is not None:
        result["height_m"] = float(height)
        result["height_type"] = "Above Takeoff"
    speed, course = num(0x0A, ">B"), num(0x0B, ">H")
    if speed is not None:
        result["ground_speed"] = float(speed)
    if course is not None and course < 360:
        result["heading"] = float(course)
    return result


def _is_nan_action(body: bytes) -> bool:
    """
    Detect Wi-Fi NAN action frames carrying ODID (ASTM F3411-22a).
    Requires the ODID NAN Service ID to be present in the frame body, which
    filters out consumer NAN traffic (Apple AirDrop/Handoff, Google Nearby
    Share) that uses the same OUI/type but a different Service ID.
    """
    if not (
        len(body) >= 6
        and body[0] == 4  # Category: Public Action
        and body[2:5] == NAN_OUI
        and body[5] == NAN_OUI_TYPE
    ):
        return False
    return ODID_NAN_SERVICE_ID in body[:64]


def _extract_nan_odid(body: bytes) -> bytes | None:
    """
    Pull the ODID payload out of a NAN Service Discovery Frame body.

    NAN Public Action Frame body layout:
        Category(1)=0x04 + Action(1)=0x09 + OUI(3) + OUI_Type(1)=0x13
        followed by NAN attributes.

    Each NAN attribute:
        AttrID(1) + Length(2, little-endian) + Body(Length)

    We walk attributes looking for the Service Descriptor Attribute (ID=3)
    whose Service ID matches the ODID Service ID hash; from its body we
    parse out the Service Info bytes that carry the ODID message.

    Some implementations stick an extra OUI-Subtype byte between OUI_Type
    and the first NAN attribute; try both offsets to be tolerant.
    """
    for start in (6, 7):
        payload = _walk_nan_attrs(body, start)
        if payload is not None:
            return payload
    return None


def _walk_nan_attrs(body: bytes, offset: int) -> bytes | None:
    while offset + 3 <= len(body):
        attr_id = body[offset]
        attr_len = struct.unpack_from("<H", body, offset + 1)[0]
        attr_end = offset + 3 + attr_len
        if attr_end > len(body):
            return None
        if attr_id == 0x03:  # Service Descriptor Attribute
            payload = _parse_nan_sda(body[offset + 3 : attr_end])
            if payload is not None:
                return payload
        offset = attr_end
    return None


def _parse_nan_sda(sda: bytes) -> bytes | None:
    """
    Parse a NAN Service Descriptor Attribute body.

    SDA layout:
        Service ID (6)        — match against ODID_NAN_SERVICE_ID
        Instance ID (1)
        Requestor Instance ID (1)
        Service Control (1)   — bit field describing which optional fields follow
        Binding Bitmap (2)    — present if Service Control bit 6
        Matching Filter       — 1-byte length + N bytes, if bit 2
        Service Response Flt  — 1-byte length + N bytes, if bit 3
        Service Info          — 1-byte length + N bytes, if bit 4 (REQUIRED for ODID)

    Inside the Service Info, ODID Wi-Fi NAN mirrors BLE/Beacon: the first byte
    is a send counter, followed by the ODID message (single message or pack).
    We strip the counter and return the message bytes for ``decode_rid_message``.
    """
    if len(sda) < 9 or sda[:6] != ODID_NAN_SERVICE_ID:
        return None
    service_control = sda[8]
    offset = 9
    # Binding Bitmap (2 bytes) — present when bit 6 set.
    if service_control & (1 << 6):
        offset += 2
    # Matching Filter — present when bit 2 set; 1-byte length + body.
    if service_control & (1 << 2):
        if offset >= len(sda):
            return None
        offset += 1 + sda[offset]
    # Service Response Filter — present when bit 3 set; 1-byte length + body.
    if service_control & (1 << 3):
        if offset >= len(sda):
            return None
        offset += 1 + sda[offset]
    # Service Info — bit 4 must be set for ODID to be carried at all.
    if not (service_control & (1 << 4)) or offset >= len(sda):
        return None
    sil = sda[offset]
    offset += 1
    if sil < 2 or offset + sil > len(sda):
        return None
    # service_info[0] is the send counter; the rest is the ODID message.
    return sda[offset + 1 : offset + sil]


def extract_rid_payload(service_data: bytes) -> tuple[str, str] | tuple[None, None]:
    """
    Strip the 2-byte ASTM header (App Code 0x0D + counter) from BLE service
    data and return (rid_payload_hex, strategy).

    ASTM F3411-22a BLE service data layout:
      Byte 0:    App Code (0x0D)
      Byte 1:    Rotation counter
      Bytes 2+:  One 25-byte ODID message (Bluetooth 4 legacy transport) or a
                 Message Pack (Bluetooth 5 extended transport, 3 + 25*N bytes)

    A Message Pack cannot fit a legacy ADV PDU (31-byte cap = 27 bytes of
    service data), so "payload longer than a single message" is how the
    caller classifies the transport as Bluetooth 5.
    """
    if len(service_data) == 27 and service_data[0] == 0x0D:
        return service_data[2:].hex(), "tail25_of_27"
    if len(service_data) == 26 and service_data[0] == 0x0D:
        return service_data[1:].hex(), "tail25_of_26"
    if len(service_data) == 25:
        return service_data.hex(), "raw25"
    if len(service_data) > 27 and service_data[0] == 0x0D:
        return service_data[2:].hex(), "pack"
    return None, None
