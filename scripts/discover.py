#!/usr/bin/env python3
"""Bounded LAN service discovery; no subnet scan, connection or TV mutation."""
import concurrent.futures
import socket
import subprocess

from common import ROOT, initialize, log, run, stamp, write_json


def mdns(kind):
    process = subprocess.Popen(["/usr/bin/dns-sd", "-B", kind, "local."], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        output = process.communicate(timeout=5)[0]
    except subprocess.TimeoutExpired:
        process.terminate()
        output = process.communicate(timeout=3)[0]
    return {"method": kind, "raw": output, "note": "Discovery window 5s; silence is not proof that no TV exists"}


def ssdp():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(4)
        client.sendto(b'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 2\r\nST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n', ("239.255.255.250", 1900))
        replies = []
        for _ in range(32):
            try:
                payload, peer = client.recvfrom(8192)
                replies.append({"address": peer[0], "raw": payload.decode(errors="replace")})
            except socket.timeout:
                break
    return {"method": "SSDP MediaRenderer", "responses": replies}


if __name__ == "__main__":
    initialize()
    results = [{"method": "adb-mdns", **run(["adb", "mdns", "services"])}]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        tasks = [executor.submit(mdns, kind) for kind in ("_androidtvremote2._tcp", "_adb-tls-connect._tcp", "_googlecast._tcp")]
        tasks.append(executor.submit(ssdp))
        for task in tasks:
            try:
                results.append(task.result())
            except (OSError, subprocess.TimeoutExpired) as exc:
                results.append({"discovery_error": str(exc)})
    path = ROOT / "audit" / f"{stamp()}-discovery.json"
    write_json(path, results)
    log("lan-discovery", evidence=str(path.relative_to(ROOT)))
    print(path)
