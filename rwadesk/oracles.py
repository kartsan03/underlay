"""Pure, bounded Solana oracle decoders. Invalid accounts return a reason string."""
import base64
import math
import struct
from datetime import datetime, timezone

KLEND_OWNER = 'KLend2g3cP87fffoy8q1mQqGKjrxjC8boSyAYavgmjD'
SCOPE_OWNER = 'HFn8GnPADiny6XqUoWE8uRPPxb29ikn4yTuPa9MF2fWJ'
PYTH_OWNER = 'rec5EKMGg6MxZYaMdyBfgwp4d5rB9T1VQH5pJv5LtFJ'
GOLD_FEED = '765d2ba906dbc32ca17cc11f5310a89e9ee1f6420508c63861f2f8ba4ee34bb2'


def pubkey(data):
    alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
    value, out = int.from_bytes(data, 'big'), ''
    while value:
        value, remainder = divmod(value, 58)
        out = alphabet[remainder] + out
    return '1' * (len(data) - len(data.lstrip(b'\0'))) + out


def account_bytes(account, owner, minimum):
    if not isinstance(account, dict):
        return 'account unavailable'
    if account.get('owner') != owner:
        return 'wrong owner'
    try:
        encoded = account.get('data_b64')
        if encoded is None:
            data = account.get('data')
            encoded = data[0] if isinstance(data, list) and len(data) == 2 and data[1] == 'base64' else None
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, TypeError):
        return 'invalid base64 data'
    return raw if len(raw) >= minimum else 'short data'


def decode_reserve(account, expected_mint=None):
    data = account_bytes(account, KLEND_OWNER, 5160)
    if isinstance(data, str):
        return data
    mint = pubkey(data[128:160])
    if expected_mint is not None and mint != expected_mint:
        return 'mint mismatch'
    if int.from_bytes(data[248:264], 'little') == 0:
        return 'zero market price'
    decimals = struct.unpack_from('<Q', data, 272)[0]
    if decimals > 30:
        return 'invalid mint decimals'
    return {'symbol': data[5032:5064].split(b'\0', 1)[0].decode('utf-8', errors='replace'),
            'mint': mint, 'decimals': decimals, 'market': pubkey(data[32:64]),
            'market_price': int.from_bytes(data[248:264], 'little') / 2**60,
            'market_price_timestamp': struct.unpack_from('<Q', data, 264)[0],
            'heuristic': list(struct.unpack_from('<3Q', data, 5064)),
            'max_twap_divergence_bps': struct.unpack_from('<Q', data, 5088)[0],
            'max_age_price_seconds': struct.unpack_from('<Q', data, 5096)[0],
            'max_age_twap_seconds': struct.unpack_from('<Q', data, 5104)[0],
            'price_feed': pubkey(data[5112:5144]),
            'price_chain': list(struct.unpack_from('<4H', data, 5144)),
            'twap_chain': list(struct.unpack_from('<4H', data, 5152))}


def decode_scope_entry(account, index):
    if not isinstance(index, int) or not 0 <= index < 512:
        return 'unused or invalid index'
    data = account_bytes(account, SCOPE_OWNER, 40 + 512 * 56)
    if isinstance(data, str):
        return data
    value, exp, slot, at = struct.unpack_from('<4Q', data, 40 + index * 56)
    if value == 0:
        return 'zero price'
    if exp > 30 or not at:
        return 'invalid exponent or timestamp'
    return {'index': index, 'value': value, 'exp': exp, 'price': value / 10**exp,
            'last_updated_slot': slot, 'unix_timestamp': at, 'oracle_mappings': pubkey(data[8:40]),
            'generic_data': list(data[40 + index * 56 + 32:40 + (index + 1) * 56])}


def decode_scope_chain(account, chain):
    if not isinstance(chain, (list, tuple)) or not 1 <= len(chain) <= 4:
        return 'invalid chain'
    entries, unused = [], False
    for index in chain:
        if index == 65535:
            unused = True
            continue
        if unused:
            return 'nontrailing unused index'
        entry = decode_scope_entry(account, index)
        if isinstance(entry, str):
            return entry
        entries.append(entry)
    if not entries:
        return 'unused index'
    price = math.prod(e['price'] for e in entries)
    if not math.isfinite(price) or price <= 0:
        return 'zero or invalid chain price'
    return {'raw_price': price, 'unix_timestamp': min(e['unix_timestamp'] for e in entries),
            'chain': [e['index'] for e in entries], 'entries': entries}


def decode_pyth(account, expected_feed=GOLD_FEED):
    data = account_bytes(account, PYTH_OWNER, 41)
    if isinstance(data, str):
        return data
    tag = data[40]
    if tag not in (0, 1):
        return 'invalid verification level'
    start = 41 if tag == 1 else 42
    if len(data) < start + 92:
        return 'short data'
    feed = data[start:start + 32].hex()
    if feed != expected_feed:
        return 'wrong feed id'
    price, conf, exp, at, prev, ema, ema_conf, slot = struct.unpack_from('<qQiqqqQQ', data, start + 32)
    if price <= 0:
        return 'zero or negative price'
    if not -30 <= exp <= 30 or at <= 0:
        return 'invalid exponent or timestamp'
    return {'feed_id': feed, 'write_authority': pubkey(data[8:40]), 'raw_price': price * 10.**exp, 'confidence': conf * 10.**exp,
            'unix_timestamp': at, 'previous_timestamp': prev, 'ema_price': ema * 10.**exp,
            'ema_confidence': ema_conf * 10.**exp, 'posted_slot': slot, 'verification': 'Full' if tag == 1 else 'Partial',
            'num_signatures': data[41] if tag == 0 else None}


def published_at(epoch):
    try:
        return datetime.fromtimestamp(epoch, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    except (ValueError, OverflowError, OSError):
        return None
