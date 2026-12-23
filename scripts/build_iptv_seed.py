#!/usr/bin/env python3
"""Build an offline seed from public IPTV-org data only (Unlicense). No Free-TV redistribution."""
import gzip, json, re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
ROOT = Path(__file__).resolve().parents[1]
source = ROOT / 'artifacts/iptv-seed'
out = ROOT / 'global-tv/app/src/main/assets'
out.mkdir(parents=True, exist_ok=True)


def public_entry(entry):
    # Skip the whole record, including its EXTINF and options, for credentialed URLs.
    url = urlsplit(entry.strip().splitlines()[-1])
    private_parameters = {"token", "auth", "authid", "av_vauth", "sign", "signature",
                          "key", "secret", "password", "username", "access_token", "api_key"}
    return url.username is None and not any(
        key.lower() in private_parameters for key in parse_qs(url.query)
    )


entries = re.split(r"(?m)(?=^#EXTINF:)", (source / "index.m3u").read_text())
m3u = entries[0] + "".join(entry for entry in entries[1:] if public_entry(entry))
ids = set(re.findall(r'tvg-id="([^"]+)"', m3u))
base_ids = {i.split('@')[0] for i in ids}
channels = json.loads((source / 'channels.json').read_text())
base = {c['id']: dict(country=c['country'], languages=[], categories=c['categories'], aliases=c['alt_names'], adult=c['is_nsfw']) for c in channels if c['id'] in base_ids}
meta = base.copy()
for feed in json.loads((source / 'feeds.json').read_text()):
    key = f"{feed['channel']}@{feed['id']}"
    if feed['channel'] in base:
        value = dict(base[feed['channel']], languages=feed['languages'])
        if key in ids: meta[key] = value
        if feed['is_main']: meta[feed['channel']] = value
for name, data in [('iptv-seed.bin', m3u), ('iptv-metadata.bin', json.dumps(meta, ensure_ascii=False, separators=(',', ':')))]:
    (out/name).write_bytes(gzip.compress(data.encode(), mtime=0))
    print(name, (out/name).stat().st_size)
