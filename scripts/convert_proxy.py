#!/usr/bin/env python3
"""Convert authorized local Mihomo nodes without sending credentials to any service."""
from pathlib import Path
import json
import os
import re
import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path.home() / 'Library/Application Support/io.github.clash-verge-rev.clash-verge-rev/clash-verge.yaml'


def convert(node, index):
    kind = node['type']
    if kind not in ('vless', 'hysteria2'):
        raise ValueError('Unsupported protocol; explicit conversion required')
    out = {'type': kind, 'tag': f'N{index:02d} · {node["name"]}',
           'server': node['server'], 'server_port': int(node['port']),
           'domain_resolver': {'server': 'bootstrap', 'strategy': 'ipv4_only'}}
    tls = {'enabled': True, 'server_name': node.get('servername', node.get('sni', node['server'])),
           'insecure': bool(node.get('skip-cert-verify', False))}
    if kind == 'vless':
        out['uuid'] = node['uuid']
        if node.get('flow'):
            out['flow'] = node['flow']
        if node.get('client-fingerprint'):
            tls['utls'] = {'enabled': True, 'fingerprint': node['client-fingerprint']}
        if node.get('reality-opts'):
            reality = node['reality-opts']
            tls['reality'] = {'enabled': True, 'public_key': reality['public-key'], 'short_id': str(reality['short-id'])}
        if node.get('network') == 'ws':
            ws = node['ws-opts']
            out['transport'] = {'type': 'ws', 'path': ws.get('path', '/'), 'headers': ws.get('headers', {})}
        elif node.get('network', 'tcp') != 'tcp':
            raise ValueError('Unsupported transport; explicit conversion required')
    else:
        out['password'] = node['password']
        ports = node.get('ports') or node.get('mport')
        if ports:
            parts = ports if isinstance(ports, list) else str(ports).split(',')
            out['server_ports'] = [re.sub(r'(\d+)-(\d+)', r'\1:\2', str(p).strip()) for p in parts]
            del out['server_port']
        if node.get('obfs'):
            out['obfs'] = {'type': node['obfs'], 'password': node['obfs-password']}
    out['tls'] = tls
    return out


def configuration(nodes, candidates):
    tags = [n['tag'] for n in nodes]
    return {
        'log': {'level': 'warn', 'timestamp': True},
        'dns': {'servers': [
            {'type': 'udp', 'tag': 'bootstrap', 'server': '192.168.0.1'},
            {'type': 'https', 'tag': 'secure-dns', 'server': '1.1.1.1', 'path': '/dns-query',
             'tls': {'enabled': True, 'server_name': 'cloudflare-dns.com'}, 'detour': '节点选择'}],
            'final': 'secure-dns', 'strategy': 'ipv4_only'},
        'inbounds': [{'type': 'tun', 'tag': 'vpn', 'address': ['172.19.0.1/30', 'fdfe:dcba:9876::1/126'],
                      'mtu': 1400, 'auto_route': True, 'strict_route': True, 'stack': 'mixed',
                      'route_exclude_address': ['192.168.0.0/24']}],
        'outbounds': [
            {'type': 'selector', 'tag': '节点选择', 'outbounds': ['自动优选'] + tags,
             'default': '自动优选', 'interrupt_exist_connections': True},
            {'type': 'urltest', 'tag': '自动优选', 'outbounds': [tags[i-1] for i in candidates],
             'url': 'https://www.gstatic.com/generate_204', 'interval': '3m', 'tolerance': 100,
             'idle_timeout': '30m', 'interrupt_exist_connections': False},
            {'type': 'direct', 'tag': 'direct', 'domain_resolver': 'bootstrap'}] + nodes,
        'route': {'auto_detect_interface': True, 'default_domain_resolver': 'bootstrap',
                  'rules': [{'port': 53, 'action': 'hijack-dns'},
                            {'ip_is_private': True, 'action': 'route', 'outbound': 'direct'}],
                  'final': '节点选择'},
        'experimental': {'cache_file': {'enabled': True}}
    }


def enable_auto_selection(config):
    """Upgrade the Sony TV profile while preserving its node and network settings."""
    auto = next(outbound for outbound in config['outbounds'] if outbound['tag'] == '自动优选')
    selector = next(outbound for outbound in config['outbounds'] if outbound['tag'] == '节点选择')
    node_tags = set(selector['outbounds']) - {auto['tag']}
    # Prefer the previously verified nodes until the first health check finishes.
    others = [outbound['tag'] for outbound in config['outbounds']
              if outbound['tag'] in node_tags and outbound['tag'] not in auto['outbounds']]
    auto['outbounds'] += others
    auto.update(interval='45s', tolerance=1, idle_timeout='30m', interrupt_exist_connections=True)
    config['outbounds'].remove(selector)
    config['route']['final'] = auto['tag']
    for server in config['dns']['servers']:
        if server.get('detour') == selector['tag']:
            server['detour'] = auto['tag']


def main():
    os.umask(0o077)
    nodes = [convert(n, i+1) for i, n in enumerate(yaml.safe_load(SOURCE.read_text())['proxies'])]
    dest = ROOT / 'private/proxy'
    dest.mkdir(parents=True, exist_ok=True)
    if not nodes:
        raise ValueError("No proxy nodes found")
    config = configuration(nodes, list(range(1, len(nodes) + 1)))
    informational = {n['tag'] for n in nodes if re.search('剩余流量|距离下次重置|套餐到期', n['tag'])}
    config['outbounds'] = [n for n in config['outbounds'] if n['tag'] not in informational]
    config['outbounds'][0]['outbounds'] = [tag for tag in config['outbounds'][0]['outbounds'] if tag not in informational]
    if not config['outbounds'][0]['outbounds']:
        raise ValueError("No usable proxy nodes found")
    enable_auto_selection(config)
    (dest / 'sony-tv-auto.json').write_text(json.dumps(config, ensure_ascii=False, indent=2))
    print(f'Converted {len(nodes)} entries; excluded {len(informational)} subscription information placeholders. Credentials stay local.')


if __name__ == '__main__':
    main()
