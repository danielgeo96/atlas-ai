import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from foundation.core import Provider, Router, Usage, Unavailable
from foundation.api import build_app
from fastapi.testclient import TestClient


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'usage.db'
        self.usage = Usage(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def test_primary_and_backup_on_quota(self):
        router = Router([Provider('a', 1, lambda t: 'one'), Provider('b', 1, lambda t: 'two')], self.usage)
        self.assertEqual(router.ask('שלום').provider, 'a')
        self.assertEqual(router.ask('שלום').provider, 'b')
        with self.assertRaises(Unavailable): router.ask('שלום')
        self.assertEqual(sum(r['count'] for r in self.usage.today()), 2)

    def test_failed_attempt_is_counted_and_falls_back(self):
        def fail(t): raise Unavailable('mock failure')
        router = Router([Provider('a', 2, fail), Provider('b', 2, lambda t: 'תשובה')], self.usage)
        self.assertEqual(router.ask('שלום').text, 'תשובה')
        self.assertEqual([r['status'] for r in self.usage.today()], ['failed', 'success'])

    def test_usage_persists(self):
        provider = Provider('a', 1, lambda t: 'ok')
        Router([provider], self.usage).ask('test')
        with self.assertRaises(Unavailable): Router([provider], Usage(self.path)).ask('test')

    def test_concurrent_limit(self):
        router = Router([Provider('a', 3, lambda t: 'ok')], self.usage)
        def run(i):
            try: router.ask(str(i)); return True
            except Unavailable: return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(run, range(16))), 3)

    def test_live_provider_rejected(self):
        with self.assertRaises(ValueError): Provider('live', 1, lambda t: 'ok', simulated=False)

    def test_empty_message(self):
        with self.assertRaises(ValueError): Router([], self.usage).ask('   ')

    def test_api_auth_usage_and_response(self):
        token = 'a' * 32
        app = build_app(Router([Provider('mock', 1, lambda t: 'שלום')], self.usage), token)
        with TestClient(app) as client:
            self.assertEqual(client.get('/health').json()['mode'], 'simulation')
            self.assertEqual(client.post('/v1/chat', json={'text':'שלום'}).status_code, 401)
            headers = {'Authorization': 'Bearer ' + token}
            response = client.post('/v1/chat', json={'text':'שלום'}, headers=headers)
            self.assertEqual(response.json(), {'text':'שלום','provider':'mock','simulated':True})
            self.assertEqual(client.post('/v1/chat', json={'text':'שלום'}, headers=headers).status_code, 503)
            self.assertEqual(client.get('/v1/usage', headers=headers).json()['attempts'][0]['count'], 1)

    def test_weak_token_rejected(self):
        with self.assertRaises(ValueError): build_app(Router([], self.usage), 'short')


if __name__ == '__main__': unittest.main()
