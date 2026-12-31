"""QuickTime USB screen-capture packets used by iPhone wired mirroring."""
from __future__ import annotations

from dataclasses import dataclass
import struct
import time


PING = 0x70696E67
SYNC = 0x73796E63
ASYN = 0x6173796E
RPLY = 0x72706C79
DICT = 0x64696374
KEYV = 0x6B657976
STRK = 0x7374726B
IDXK = 0x6964786B
BULV = 0x62756C76
STRV = 0x73747276
DATV = 0x64617476
NMBV = 0x6E6D6276
FDSC = 0x66647363
SBUF = 0x73627566
OPTS = 0x6F707473
STIA = 0x73746961
SDAT = 0x73646174
SATT = 0x73617474
SARY = 0x73617279
SSIZ = 0x7373697A
NSMP = 0x6E736D70
MDIA = 0x6D646961
VDIM = 0x7664696D
CODC = 0x636F6463
EXTN = 0x6578746E

CWPA = 0x63777061
AFMT = 0x61666D74
CVRP = 0x63767270
CLOK = 0x636C6F6B
TIME = 0x74696D65
SKEW = 0x736B6577
OG = 0x676F2120
STOP = 0x73746F70
FEED = 0x66656564
NEED = 0x6E656564
HPD1 = 0x68706431
HPA1 = 0x68706131
HPD0 = 0x68706430
HPA0 = 0x68706130

EMPTY_CLOCK = 1
AUDIO_ASBD = bytes.fromhex(
    "000000000070e7406d63706c0c00000004000000010000000400000002000000"
    "1000000000000000000000000070e740000000000070e740"
)


def _u32(data, offset=0):
    return struct.unpack_from("<I", data, offset)[0]


def _u64(data, offset=0):
    return struct.unpack_from("<Q", data, offset)[0]


def _pack_header(magic, length):
    return struct.pack("<II", length, magic)


def ping_packet():
    return bytes.fromhex("10000000676e69700000000001000000")


def _serialize_value(value):
    if isinstance(value, bool):
        return _pack_header(BULV, 9) + bytes([1 if value else 0])
    if isinstance(value, tuple) and value[0] == "nmbv":
        kind, number = value[1], value[2]
        if kind == 6:
            return _pack_header(NMBV, 17) + bytes([6]) + struct.pack("<d", float(number))
        if kind == 3:
            return _pack_header(NMBV, 13) + bytes([3]) + struct.pack("<I", int(number))
        raise ValueError("unsupported number")
    if isinstance(value, str):
        raw = value.encode("utf8")
        return _pack_header(STRV, 8 + len(raw)) + raw
    if isinstance(value, (bytes, bytearray)):
        return _pack_header(DATV, 8 + len(value)) + bytes(value)
    if isinstance(value, list):
        return serialize_dict(value)
    raise TypeError(type(value))


def serialize_dict(entries):
    body = b""
    for key, value in entries:
        key_raw = key.encode("utf8")
        key_bytes = _pack_header(STRK, 8 + len(key_raw)) + key_raw
        value_bytes = _serialize_value(value)
        body += _pack_header(KEYV, 8 + len(key_bytes) + len(value_bytes)) + key_bytes + value_bytes
    return _pack_header(DICT, 8 + len(body)) + body


def _asyn_dict(subtype, clock, entries):
    payload = serialize_dict(entries)
    return struct.pack("<IIQI", 20 + len(payload), ASYN, clock, subtype) + payload


def hpd1_packet():
    return _asyn_dict(HPD1, EMPTY_CLOCK, [
        ("Valeria", True),
        ("HEVCDecoderSupports444", True),
        ("DisplaySize", [("Width", ("nmbv", 6, 1920.0)), ("Height", ("nmbv", 6, 1200.0))]),
    ])


def hpa1_packet(clock):
    return _asyn_dict(HPA1, clock, [
        ("BufferAheadInterval", ("nmbv", 6, 0.07300000000000001)),
        ("deviceUID", "Valeria"),
        ("ScreenLatency", ("nmbv", 6, 0.04)),
        ("formats", AUDIO_ASBD),
        ("EDIDAC3Support", ("nmbv", 3, 0)),
        ("deviceName", "Valeria"),
    ])


def need_packet(clock):
    return struct.pack("<IIQI", 20, ASYN, clock, NEED)


def hpd0_packet():
    return struct.pack("<IIQI", 20, ASYN, EMPTY_CLOCK, HPD0)


def hpa0_packet(clock):
    return struct.pack("<IIQI", 20, ASYN, clock, HPA0)


def clock_reply(correlation, clock):
    return struct.pack("<IIQI Q", 28, RPLY, correlation, 0, clock)


def afmt_reply(correlation):
    payload = serialize_dict([("Error", ("nmbv", 3, 0))])
    return struct.pack("<IIQI", 20 + len(payload), RPLY, correlation, 0) + payload


def time_reply(correlation, nanos=None):
    value = time.monotonic_ns() if nanos is None else nanos
    stamp = struct.pack("<qIIq", value, 1_000_000_000, 1, 0)
    return struct.pack("<IIQI", 44, RPLY, correlation, 0) + stamp


def skew_reply(correlation, skew=48000.0):
    return struct.pack("<IIQI d", 24, RPLY, correlation, 0, skew)


def og_reply(correlation):
    return struct.pack("<IIQII", 24, RPLY, correlation, 0, 0)


def stop_reply(correlation):
    return struct.pack("<IIQII", 24, RPLY, correlation, 0, 0)


def _parse_length_magic(data, magic):
    if len(data) < 8:
        raise ValueError("packet truncated")
    length, found = struct.unpack_from("<II", data)
    if found != magic or length < 8 or length > len(data):
        raise ValueError("packet format mismatch")
    return data[8:length], data[length:]


def parse_dict(data, magic=DICT):
    body, _ = _parse_length_magic(data, magic)
    entries = []
    while body:
        pair, body = _parse_length_magic(body, KEYV)
        if _u32(pair, 4) == STRK:
            key_len = _u32(pair)
            key = pair[8:key_len].decode("utf8")
            value_data = pair[key_len:]
        elif _u32(pair, 4) == IDXK:
            key_len = _u32(pair)
            key = struct.unpack_from("<H", pair, 8)[0]
            value_data = pair[key_len:]
        else:
            raise ValueError("unknown dictionary key")
        entries.append((key, parse_value(value_data)))
    return entries


def parse_value(data):
    length, magic = struct.unpack_from("<II", data)
    payload = data[8:length]
    if magic == STRV:
        return payload.decode("utf8")
    if magic == DATV:
        return payload
    if magic == BULV:
        return payload[:1] == b"\x01"
    if magic == NMBV:
        kind = payload[0]
        if kind == 6:
            return struct.unpack_from("<d", payload, 1)[0]
        if kind in (3, 5):
            return struct.unpack_from("<I", payload, 1)[0]
        return struct.unpack_from("<Q", payload, 1)[0]
    if magic == DICT:
        try:
            return parse_dict(data)
        except ValueError:
            return parse_dict(data)
    if magic == FDSC:
        return parse_format(data)
    if magic in (SATT, SARY, EXTN):
        return parse_dict(data, magic if magic != SARY else DICT)
    raise ValueError(f"unknown value {magic:#x}")


def dict_get(entries, key):
    for item_key, value in entries:
        if item_key == key:
            return value
    raise KeyError(key)


def _avc_parameter_sets(blob):
    """Read the first SPS and PPS from an AVCDecoderConfigurationRecord."""
    def read_group(offset, count, nal_type):
        first = b""
        for _ in range(count):
            # Unlike the QuickTime envelope, NAL sizes are big-endian.
            size = int.from_bytes(blob[offset:offset + 2], "big")
            offset += 2
            nal = blob[offset:offset + size]
            if not size or len(nal) != size or (nal[0] & 31) != nal_type:
                raise ValueError("invalid AVC parameter set")
            first = first or nal
            offset += size
        return first, offset

    sps, offset = read_group(6, blob[5] & 31, 7)
    pps, _ = read_group(offset + 1, blob[offset], 8)
    return sps, pps


def parse_format(data):
    body, _ = _parse_length_magic(data, FDSC)
    media, body = _parse_length_magic(body, MDIA)
    media_type = _u32(media)
    if media_type != 0x76696465:
        return {"media": media_type}
    dims, body = _parse_length_magic(body, VDIM)
    width, height = struct.unpack_from("<II", dims)
    codec, body = _parse_length_magic(body, CODC)
    extensions = parse_dict(body, EXTN)
    try:
        sps, pps = _avc_parameter_sets(dict_get(dict_get(extensions, 49), 105))
    except (KeyError, IndexError, TypeError, ValueError):
        sps = pps = b""
    return {"media": media_type, "width": width, "height": height, "codec": _u32(codec),
            "sps": sps, "pps": pps}


@dataclass
class CvrpPacket:
    correlation: int
    device_clock: int
    width: int
    height: int
    sps: bytes
    pps: bytes


@dataclass
class FeedSample:
    clock: int
    avcc: bytes
    format: dict | None


def parse_sync(data):
    if _u32(data) != SYNC:
        raise ValueError("not a sync packet")
    return _u64(data, 4), _u32(data, 12), _u64(data, 16), data[24:]


def parse_cvrp(data):
    _, subtype, correlation, rest = parse_sync(data)
    if subtype != CVRP:
        raise ValueError("not CVRP")
    device_clock = _u64(rest)
    entries = parse_dict(rest[8:])
    fmt = None
    for _, value in entries:
        if isinstance(value, dict) and value.get("sps"):
            fmt = value
            break
        if isinstance(value, list):
            for _, nested in value:
                if isinstance(nested, dict) and nested.get("media") == 0x76696465:
                    fmt = nested
                    break
                if isinstance(nested, list):
                    for _, deep in nested:
                        if isinstance(deep, dict) and deep.get("sps") is not None:
                            fmt = deep
    if fmt is None:
        fmt = _find_format(entries) or {"width": 0, "height": 0, "sps": b"", "pps": b""}
    return CvrpPacket(correlation, device_clock, fmt.get("width", 0), fmt.get("height", 0),
                      fmt.get("sps", b""), fmt.get("pps", b""))


def _find_format(value):
    if isinstance(value, dict) and "sps" in value:
        return value
    if isinstance(value, list):
        for _, nested in value:
            found = _find_format(nested)
            if found:
                return found
    return None


def parse_feed(data):
    if _u32(data) != ASYN or _u32(data, 12) != FEED:
        raise ValueError("not FEED")
    clock = _u64(data, 4)
    body, _ = _parse_length_magic(data[16:], SBUF)
    avcc = b""
    fmt = None
    while body:
        magic = _u32(body, 4)
        length = _u32(body)
        chunk = body[:length]
        body = body[length:]
        if magic == SDAT:
            avcc = chunk[8:]
        elif magic == FDSC:
            fmt = parse_format(chunk)
        elif magic in (OPTS, STIA, NSMP, SSIZ, SATT, SARY):
            continue
        else:
            continue
    return FeedSample(clock, avcc, fmt)


def annexb_from_avcc(data):
    out = bytearray()
    offset = 0
    while offset + 4 <= len(data):
        size = struct.unpack_from(">I", data, offset)[0]
        offset += 4
        if size <= 0 or offset + size > len(data):
            break
        out += b"\x00\x00\x00\x01" + data[offset:offset + size]
        offset += size
    return bytes(out)


def parameter_sets(sps, pps):
    prefix = b""
    if sps:
        prefix += b"\x00\x00\x00\x01" + sps
    if pps:
        prefix += b"\x00\x00\x00\x01" + pps
    return prefix


class QtSession:
    def __init__(self, clock=None):
        self._clock = clock or (lambda: time.monotonic_ns() | 1)
        self.local_audio = 0
        self.local_video = 0
        self.device_video = 0
        self.need = b""
        self.sps = b""
        self.pps = b""
        self.started = False

    def handle(self, payload):
        magic = _u32(payload)
        if magic == PING:
            return [ping_packet()], []
        if magic == SYNC:
            return self._sync(payload), []
        if magic == ASYN:
            return self._asyn(payload)
        return [], []

    def _sync(self, payload):
        _, subtype, correlation, _ = parse_sync(payload)
        if subtype == CWPA:
            # Answer the clock request, but only subscribe to the display.
            # The Windows viewer consumes no audio. Duplicate HPD1 plus HPA1
            # can leave iOS sending audio without further video samples.
            self.local_audio = self._clock()
            return [hpd1_packet(), clock_reply(correlation, self.local_audio)]
        if subtype == AFMT:
            return [afmt_reply(correlation)]
        if subtype == CVRP:
            packet = parse_cvrp(payload)
            self.device_video = packet.device_clock
            self.local_video = self._clock()
            self.sps, self.pps = packet.sps, packet.pps
            self.need = need_packet(self.device_video)
            self.started = True
            return [self.need, clock_reply(correlation, self.local_video)]
        if subtype == CLOK:
            return [clock_reply(correlation, self._clock())]
        if subtype == TIME:
            return [time_reply(correlation)]
        if subtype == SKEW:
            return [skew_reply(correlation)]
        if subtype == OG:
            return [og_reply(correlation)]
        if subtype == STOP:
            return [stop_reply(correlation)]
        return []

    def _asyn(self, payload):
        subtype = _u32(payload, 12)
        if subtype != FEED:
            return [], []
        sample = parse_feed(payload)
        if sample.format:
            self.sps = sample.format.get("sps") or self.sps
            self.pps = sample.format.get("pps") or self.pps
        frame = parameter_sets(self.sps, self.pps) + annexb_from_avcc(sample.avcc)
        replies = [self.need] if self.need else []
        return replies, [frame] if sample.avcc else []

    def shutdown(self):
        return [hpd0_packet()]
