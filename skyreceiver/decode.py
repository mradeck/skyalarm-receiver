"""Passive decoders. No raw frames or operator fields leave this module."""

import struct

from . import odid


def radiotap(packet):
    """Return payload offset and actual channel frequency, if provided by driver."""
    if len(packet) < 8 or packet[0] != 0:
        return None
    size, flags = struct.unpack_from("<HI", packet, 2)
    if not 8 <= size <= len(packet):
        return None
    cursor = 8
    word = flags
    while word & 0x80000000:
        if cursor + 4 > size:
            return None
        word = struct.unpack_from("<I", packet, cursor)[0]
        cursor += 4
    if flags & 1:
        cursor = ((cursor + 7) & ~7) + 8
    if flags & 2:
        if cursor >= size or packet[cursor] & 0x40:  # BADFCS
            return None
        cursor += 1
    if flags & 4:
        cursor += 1
    freq = None
    if flags & 8:
        cursor = (cursor + 1) & ~1
        if cursor + 4 > size:
            return None
        freq = struct.unpack_from("<H", packet, cursor)[0]
        cursor += 4
    return (size, freq) if cursor <= size else None


def messages(payload):
    if not payload:
        return None
    if odid._is_message_pack(payload):
        blocks = [payload[i : i + 25] for i in range(3, 3 + 25 * payload[2], 25)]
    elif len(payload) == 25:
        blocks = [payload]
    else:
        return None
    identity = location = None
    for block in blocks:
        kind = block[0] >> 4
        if kind == 0:
            basic = odid.parse_basic_id(block)
            if basic["uas_id"] and basic["id_type_raw"] in (1, 2, 3, 4):
                identity = (basic["id_type_raw"], basic["uas_id"])
        elif kind == 1:
            location = odid.parse_location(block)
            if block[3] == 255 and block[1] & 1:
                location.pop("ground_speed", None)
    if identity or location:
        return identity, location


def wifi(packet):
    meta = radiotap(packet)
    if not meta:
        return None
    offset, freq = meta
    frame = packet[offset:]
    hdr = odid._parse_dot11_mgmt(frame)
    if not hdr:
        return None
    subtype, mac, start = hdr
    body = frame[start:]
    result = None
    if subtype == 8:
        result = messages(odid._extract_beacon_rid(body))
        if not result:
            payload = odid._extract_beacon_frdid(body)
            fr = odid.parse_frdid(payload) if payload else None
            if fr:
                identity = (1, fr["serial"]) if "serial" in fr else (0, fr["french_id"])
                result = identity, fr
    elif subtype == 13 and odid._is_nan_action(body):
        result = messages(odid._extract_nan_odid(body))
    if result:
        return mac, freq, result


def bluetooth(service_data):
    for uuid, data in service_data.items():
        if uuid.lower() in ("fffa", "0000fffa-0000-1000-8000-00805f9b34fb"):
            payload, _ = odid.extract_rid_payload(data)
            if payload:
                return messages(bytes.fromhex(payload))
