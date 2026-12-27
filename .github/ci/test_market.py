import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import market
import publish


REPO = Path(__file__).resolve().parents[2]


class TestMarket(unittest.TestCase):
    def test_discovery(self):
        first, second = 'a'*40, 'b'*40
        refs = [f'{first} refs/tags/{name}' for name in
                ['v1.0.2', 'v1.0.10', 'v1.0.1-alpha', 'v01.0.0', 'not-a-tag']]
        refs.append(f'{second} refs/tags/v1.0.2^{{}}')
        self.assertEqual(market.select(refs, 'v1.0.0', '', '', True), ('v1.0.2', second))
        self.assertIsNone(market.select(refs, 'v1.0.10', '', '', True))
        pending = dict(tag='v1.0.10', source=first)
        self.assertEqual(market.select(refs, 'v1.0.0', '', '', True, pending), ('v1.0.10', first))
        with self.assertRaises(ValueError):
            market.select(refs, 'v1.0.0', '', '', True, dict(pending, source=second))
        for tag, pin in [('v1.0.2', first), ('main', ''), ('v1.0.1-alpha', '')]:
            with self.assertRaises(ValueError):
                market.select(refs, 'v1.0.0', tag, pin, True)
        with self.assertRaises(ValueError):
            market.select(refs, 'v1.0.2', 'v1.0.2', '', True)

    def test_signed_package(self):
        state = json.loads((REPO/'market.json').read_bytes())
        raw = (REPO/'catalog.json').read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.assertEqual(market.package(raw, state['tag'], state['source'], REPO, out, 0), state)
            with ZipFile(next(out.glob('*.zip'))) as archive:
                for name in archive.namelist():
                    self.assertEqual(archive.read(name), (REPO/name).read_bytes())
            with self.assertRaisesRegex(ValueError, 'expired'):
                market.package(raw, state['tag'], state['source'], REPO, out, 253402300799)
        with self.assertRaisesRegex(ValueError, 'signature'):
            market.verify_catalog(raw.replace(b'tech.yunn', b'evil.yunn', 1))
        with self.assertRaisesRegex(ValueError, 'build'):
            market.verify_catalog(raw, [])
        with patch.object(market, 'PUBLISHER', market.ROOT):
            with self.assertRaises(ValueError):
                market.verify_catalog(raw)

    def test_commit_and_recover(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path.cwd()
            self.addCleanup(os.chdir, old)
            os.chdir(tmp)
            out = Path(tmp)/'build'
            (out/'packages').mkdir(parents=True)
            (out/'packages/example').write_text('data')
            (out/'SHA256SUMS').write_text('sums')
            (out/'catalog.json').write_bytes(b'next')
            state = dict(tag='v1.0.1', source='c'*40, revision=2, sha256=market.digest(b'next'))
            (out/'market.json').write_text(json.dumps(state))
            subprocess.run(['git', 'init', '-q', '--bare', 'remote'], check=True)
            subprocess.run(['git', 'init', '-q', '-b', 'main', 'local'], check=True)
            os.chdir('local')
            publish.run('git', 'remote', 'add', 'origin', str(Path(tmp)/'remote'))
            Path('catalog.json').write_bytes(b'prior')
            Path('market.json').write_text(json.dumps(dict(
                tag=market.BASE, revision=1, sha256=market.digest(b'prior'))))
            publish.commit(out, state)
            publish.commit(out, state)
            self.assertEqual(publish.run('git', 'rev-parse', 'HEAD'), publish.run('git', 'rev-parse', state['tag']))
            with self.assertRaisesRegex(ValueError, 'changed'):
                publish.commit(out, dict(state, source='d'*40))

    def test_draft_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            state = dict(tag='v1.0.1', source='c'*40, revision=2, sha256='b'*64)
            for name in ['catalog.json', 'catalog.pub', 'SHA256SUMS', 'yunn-ui-plugins-1.0.1.zip']:
                (out/name).write_text(name)
            draft = {'assets': [], 'isDraft': True}
            def gh(*args):
                match args[2]:
                    case 'list': return state['tag'] if 'body' in draft else ''
                    case 'create': draft['body'] = args[-1]
                    case 'view': return json.dumps(draft)
                    case 'upload':
                        for path in map(Path, args[4:]):
                            draft['assets'].append(dict(name=path.name, digest='sha256:'+market.digest(path.read_bytes())))
                            if len(draft['assets']) == 1:
                                raise TimeoutError()
                    case 'edit': draft['isDraft'] = False
                    case _: self.fail(args)
            with patch.object(publish, 'run', gh):
                with self.assertRaises(TimeoutError):
                    publish.release(out, state)
                self.assertTrue(draft['isDraft'])
                publish.release(out, state)
                self.assertEqual(len(draft['assets']), 4)
                self.assertFalse(draft['isDraft'])
                with self.assertRaises(ValueError):
                    publish.release(out, state)
