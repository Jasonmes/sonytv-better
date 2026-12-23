"""Credential preservation and routing regression tests use invented test fixtures."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('convert_proxy', Path(__file__).resolve().parents[1] / 'scripts/convert_proxy.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ProxyConversionTest(unittest.TestCase):
    def test_reality_preserves_authentication(self):
        node = {'name': 'fixture', 'type': 'vless', 'server': 'test.invalid', 'port': 443,
                'uuid': 'fixture-uuid', 'tls': True, 'network': 'tcp', 'flow': 'xtls-rprx-vision',
                'servername': 'tls.invalid', 'client-fingerprint': 'chrome',
                'reality-opts': {'public-key': 'fixture-key', 'short-id': '0012'}}
        result = module.convert(node, 1)
        self.assertEqual(result['uuid'], node['uuid'])
        self.assertEqual(result['tls']['reality']['short_id'], '0012')
        self.assertEqual(result['tls']['reality']['public_key'], 'fixture-key')
        self.assertEqual(result['flow'], node['flow'])

    def test_websocket_preserves_path_and_headers(self):
        node = {'name': 'fixture', 'type': 'vless', 'server': 'test.invalid', 'port': 443,
                'uuid': 'fixture', 'tls': True, 'network': 'ws',
                'ws-opts': {'path': '/fixture?foo=bar', 'headers': {'Host': 'tls.invalid'}}}
        self.assertEqual(module.convert(node, 1)['transport'],
                         {'type': 'ws', 'path': '/fixture?foo=bar', 'headers': {'Host': 'tls.invalid'}})

    def test_hysteria_port_hopping_and_password(self):
        node = {'name': 'fixture', 'type': 'hysteria2', 'server': 'test.invalid', 'port': 443,
                'ports': '2000-3000,4000', 'password': 'fixture-password', 'skip-cert-verify': True}
        result = module.convert(node, 1)
        self.assertEqual(result['password'], node['password'])
        self.assertEqual(result['server_ports'], ['2000:3000', '4000'])
        self.assertNotIn('server_port', result)
        self.assertTrue(result['tls']['insecure'])

    def test_unknown_protocol_is_not_silently_dropped(self):
        with self.assertRaises(ValueError):
            module.convert({'type': 'unknown'}, 1)

    def test_tv_has_no_mac_proxy_dependency(self):
        config = module.configuration([{'tag': 'fixture'}], [1])
        self.assertEqual(config['inbounds'][0]['type'], 'tun')
        self.assertIn('192.168.0.0/24', config['inbounds'][0]['route_exclude_address'])
        self.assertEqual(config['dns']['servers'][1]['detour'], '节点选择')
        self.assertEqual(config['route']['rules'][0]['action'], 'hijack-dns')

    def test_active_profile_uses_all_nodes_for_both_traffic_and_dns(self):
        config = module.configuration([
            {'type': 'vless', 'tag': 'first'},
            {'type': 'hysteria2', 'tag': 'verified'},
        ], [2])
        module.enable_auto_selection(config)
        auto = config['outbounds'][0]
        self.assertEqual(auto['outbounds'], ['verified', 'first'])
        self.assertTrue(auto['interrupt_exist_connections'])
        self.assertEqual(config['route']['final'], auto['tag'])
        self.assertEqual(config['dns']['servers'][1]['detour'], auto['tag'])
        self.assertEqual(config['route']['rules'][1]['outbound'], 'direct')
        self.assertFalse(any(outbound['type'] == 'selector' for outbound in config['outbounds']))


if __name__ == '__main__':
    unittest.main()
