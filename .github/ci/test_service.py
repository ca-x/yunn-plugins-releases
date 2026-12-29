import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import market
import service

SOURCE = 'a' * 40


class ServiceTest(unittest.TestCase):
    def test_independent_tags_and_distribution(self):
        refs = []
        for slug, core, notice in [('lx', '0.3.44', 'rquickjs.txt'), ('mygo', '0.3.49', 'rquickjs.txt'),
                                   ('netease', '0.3.52', 'README.md'), ('musicnest', '0.3.52', 'THIRD-PARTY.txt')]:
            tag = slug + '-v0.1.0'
            refs.append(f'{SOURCE} refs/tags/{tag}')
            name, number, profile = service.resolve(tag, SOURCE, 'publish')
            self.assertEqual((name, number, profile['core'], profile['notice']), (slug, '0.1.0', core, notice))
            self.assertIs(profile['market'], slug != 'musicnest')
        self.assertIsNone(market.select(refs, market.BASE, '', '', True))
        with self.assertRaisesRegex(ValueError, 'templates'):
            service.resolve('musicnest-v0.1.0', SOURCE, 'renew')
        for tag in ['v1.0.0', 'other-v1.0.0', 'netease-v0.01.0', 'lx-v4294967296.0.0', 'mygo-v1.2.3-rc1']:
            with self.assertRaises(ValueError):
                service.resolve(tag, SOURCE, 'check')
        with self.assertRaises(ValueError):
            service.resolve('netease-v0.1.0', SOURCE[:-1], 'publish')

    @patch('service.subprocess.check_output')
    def test_core_gate_is_anonymous_and_requires_both_platforms(self, inspect):
        for slug in ('lx', 'mygo'):
            service.check_core(service.PROFILES[slug])
        inspect.assert_not_called()
        for slug in ('netease', 'musicnest'):
            images = [{'platform': {'os': 'linux', 'architecture': arch}} for arch in ('amd64', 'arm64')]
            inspect.return_value = json.dumps({'manifests': images[:1]})
            with self.assertRaisesRegex(ValueError, 'both Linux'):
                service.check_core(service.PROFILES[slug])
            inspect.return_value = json.dumps({'manifests': images})
            service.check_core(service.PROFILES[slug])
            self.assertEqual(inspect.call_args.args[0], ['docker', 'manifest', 'inspect', 'ghcr.io/ca-x/yunn-core:' + ('0.3.54' if slug == 'netease' else '0.3.52')])
            self.assertIn('DOCKER_CONFIG', inspect.call_args.kwargs['env'])

    def verify(self, slug, manifest, arch='x86_64', **changes):
        # A header, not an executable. The verifier must never run the worker or pack script.
        worker = b'\x7fELF\x02\x01' + bytes(12) + service.MACHINES[arch].to_bytes(2, 'little')
        profile = service.PROFILES[slug]
        files = {'REVISION': (SOURCE+'\n').encode(), 'worker': worker, 'README.md': b'usage',
                 'pack.mjs': b'throw Error()', f"{slug}/{profile['notice']}": b'license',
                 f'{slug}/manifest.json': json.dumps(manifest).encode()}
        files.update(changes)
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/'service.tar.gz'
            with tarfile.open(file, 'w:gz') as archive:
                for name, data in files.items():
                    member = tarfile.TarInfo('./' + name)
                    member.size = len(data)
                    archive.addfile(member, io.BytesIO(data))
            service.verify(file, arch, SOURCE, slug, '0.1.0')

    def test_native_packages_and_unbound_template(self):
        for slug in ('lx', 'mygo', 'netease', 'musicnest'):
            manifest = dict(id='tech.yunn.' + slug, name=service.PROFILES[slug]['name'], version='0.1.0',
                            protocol=2, request=['ui'], settings=[], browse=dict(actions=['search']))
            if slug == 'netease':
                manifest['browse'].update(lyrics=True, hosts=['music.163.com'], metadataProbe=True)
            if slug == 'musicnest':
                manifest['browse'].update(lyrics=True, hosts=[])
                manifest['settings'] = [dict(key='host', type='choice', options=[])]
            for arch in service.MACHINES:
                self.verify(slug, manifest, arch)
            if slug in ('netease', 'musicnest'):
                for change in [dict(lyrics=False), dict(lyrics=1), dict(hosts=['other.example.org'])]:
                    with self.assertRaises(ValueError):
                        self.verify(slug, dict(manifest, browse=dict(manifest['browse'], **change)))
                del manifest['browse']['lyrics']
                with self.assertRaises(ValueError):
                    self.verify(slug, manifest)

    def test_netease_account_requires_new_core_and_exact_hosts(self):
        slug, number, profile = service.resolve('netease-v0.1.1', SOURCE, 'publish')
        self.assertEqual(profile['core'], '0.3.54')
        hosts = dict(api=['music.163.com'], media=[f'm{i}.music.126.net' for i in (7, 8, 10, 701, 801)])
        manifest = dict(id='tech.yunn.netease', name=profile['name'], version=number, protocol=2,
                        request=['ui'], settings=[], autoHosts=hosts,
                        editor=dict(messages=dict(account=['扫码登录网易云音乐', 'Scan to sign in to NetEase Cloud Music'])),
                        browse=dict(actions=['search'], lyrics=True, hosts=['music.163.com'], metadataProbe=True))
        service.check_manifest(manifest, slug, number)
        for change in [dict(autoHosts=dict(hosts, api=['other.example.org'])),
                       dict(autoHosts=dict(hosts, media=hosts['media'] + ['untrusted.example.org'])),
                       dict(autoHosts=None), dict(editor={}), dict(settings=[dict(key='other')])]:
            with self.assertRaises(ValueError):
                service.check_manifest(dict(manifest, **change), slug, number)

    def test_reject_mismatched_metadata_and_extra_files(self):
        manifest = dict(id='tech.yunn.netease', name='网易云音乐 / NetEase Cloud Music', version='0.1.0',
                        protocol=2, request=['ui'], settings=[],
                        browse=dict(actions=['search'], lyrics=True, hosts=['music.163.com'], metadataProbe=True))
        for change in [dict(id='tech.yunn.mygo'), dict(version='0.1.1'), dict(name='other'),
                       dict(protocol=1), dict(min_version='0.3.52'), dict(autoHosts={})]:
            with self.assertRaises(ValueError):
                self.verify('netease', dict(manifest, **change))
        for change in [{'REVISION': b'wrong'}, {'netease/README.md': b''}, {'lx/rquickjs.txt': b'wrong'},
                       {'worker': b'\x7fELF\x02\x01' + bytes(12) + b'\xb7\x00'}]:
            with self.assertRaises(ValueError):
                self.verify('netease', manifest, **change)
