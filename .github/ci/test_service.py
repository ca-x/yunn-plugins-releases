import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import market
import service

SOURCE = 'a' * 40
LYRIC_SOURCES = [
    dict(key='netease', label=['网易云音乐', 'NetEase Cloud Music'], hosts=['music.163.com']),
    dict(key='qq', label=['QQ 音乐', 'QQ Music'], hosts=['c.y.qq.com', 'u.y.qq.com']),
    dict(key='kuwo', label=['酷我音乐', 'Kuwo Music'], hosts=['search.kuwo.cn', 'www.kuwo.cn']),
    dict(key='kugou', label=['酷狗音乐', 'Kugou Music'],
         hosts=['songsearch.kugou.com', 'krcs.kugou.com', 'lyrics.kugou.com']),
]
LYRICS = dict(id='tech.yunn.lyrics', name='附加歌词源 / Additional lyric sources', version='0.1.0',
              protocol=2, request=['ui'], settings=[], lyricSearch=dict(version=1, sources=LYRIC_SOURCES))
STYLES = dict(id='tech.yunn.lyricstyles', name='歌词效果 / Lyric styles', version='0.1.0',
              protocol=2, request=['ui'], settings=[], lyricStyles=dict(version=1))
PLAYERS = dict(id='tech.yunn.players', name='播放器主题 / Player themes', version='0.1.0',
               protocol=2, request=['ui'], settings=[], playerThemes=dict(version=1))
RADIO = dict(id='tech.yunn.radio', name='世界电台 / Radio Browser', version='0.1.0', protocol=2,
             request=['ui'], settings=[], browse=dict(actions=['search'], metadataProbe=True,
                 hosts=['de1.api.radio-browser.info', 'fi1.api.radio-browser.info']),
             editor=dict(groups=[], maintenance=['permissions'],
                         messages=dict(add=['添加', 'Add'], hostHint=['播放权限', 'Playback permissions']),
                         pages=[dict(view=view, title=['标题', 'Title'], description=['说明', 'Description'])
                                for view in ('sources', 'import', 'guide')]))


class ServiceTest(unittest.TestCase):
    def test_personal_and_radio_require_new_core(self):
        for slug in ('radio', 'netease'):
            for mode in ('check', 'publish', 'renew'):
                _, _, profile = service.resolve(slug + '-v0.2.0', SOURCE, mode)
                self.assertEqual(profile['core'], '0.3.64')

    def test_netease_player_v1_requires_session_broker(self):
        for mode in ('check', 'publish', 'renew'):
            _, _, profile = service.resolve('netease-v0.2.1', SOURCE, mode)
            self.assertEqual(profile['core'], '0.3.65')
            _, _, profile = service.resolve('netease-v0.2.2', SOURCE, mode)
            self.assertEqual(profile['core'], '0.3.68')

    def test_independent_tags_and_distribution(self):
        refs = []
        for slug, core, notice in [('lx', '0.3.44', 'rquickjs.txt'), ('mygo', '0.3.49', 'rquickjs.txt'),
                                   ('netease', '0.3.52', 'README.md'), ('musicnest', '0.3.52', 'THIRD-PARTY.txt'),
                                   ('lyrics', '0.3.54', 'README.md'), ('radio', '0.3.63', 'README.md'),
                                   ('lyricstyles', '0.3.70', 'README.md'), ('players', '0.3.71', 'README.md')]:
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
        for slug, core in [('netease', '0.3.54'), ('musicnest', '0.3.52'), ('lyrics', '0.3.54'),
                           ('radio', '0.3.63'), ('lyricstyles', '0.3.70'), ('players', '0.3.71')]:
            images = [{'platform': {'os': 'linux', 'architecture': arch}} for arch in ('amd64', 'arm64')]
            inspect.return_value = json.dumps({'manifests': images[:1]})
            with self.assertRaisesRegex(ValueError, 'both Linux'):
                service.check_core(service.PROFILES[slug])
            inspect.return_value = json.dumps({'manifests': images})
            service.check_core(service.PROFILES[slug])
            self.assertEqual(inspect.call_args.args[0], ['docker', 'manifest', 'inspect', 'ghcr.io/ca-x/yunn-core:' + core])
            self.assertIn('DOCKER_CONFIG', inspect.call_args.kwargs['env'])

    @patch('service.sys.argv', ['service.py', 'resolve'])
    def test_lyrics_market_without_playback_slot(self):
        for tag, core in [('lyrics-v0.1.0', '0.3.54'), ('lyrics-v0.1.1', '0.3.70'),
                          ('netease-v0.1.1', '0.3.54'), ('radio-v0.1.0', '0.3.63')]:
            with patch('service.os.environ', dict(TAG=tag, SOURCE=SOURCE, MODE='renew')), \
                    patch('sys.stdout', new_callable=io.StringIO) as output:
                service.main()
            result = dict(line.split('=', 1) for line in output.getvalue().splitlines())
            self.assertEqual(result['market'], 'true')
            self.assertIn('Core ≥ ' + core, result['notes'])
            if tag.startswith('lyrics-'):
                self.assertEqual(result['title'], LYRICS['name'])
                self.assertNotIn('5001', result['notes'])
            else:
                self.assertIn('授权槽 5001', result['notes'])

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

    def test_radio_packages_pin_both_directories_and_search_only(self):
        for arch in service.MACHINES:
            self.verify('radio', RADIO, arch)
        for change in [{'radio/README.md': b''}, {'REVISION': b'other'}, {'radio/worker': b'other'},
                       {'worker': b'\x7fELF\x02\x01' + bytes(12) + b'\xb7\x00'}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.verify('radio', RADIO, **change)
        for change in [dict(id='tech.yunn.netease'), dict(name='other'), dict(version='0.1.1'),
                       dict(protocol=2.0), dict(request=['ui', 'player.transport']), dict(settings=[{}]),
                       dict(lyricSearch=None), dict(autoHosts={}), dict(sha256='other'), dict(editor=None)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                service.check_manifest(dict(RADIO, **change), 'radio', '0.1.0')
        hosts = RADIO['browse']['hosts']
        for change in [dict(hosts=hosts[:1]), dict(hosts=hosts[::-1]), dict(hosts=hosts + ['other.example.org']),
                       dict(hosts=['*.radio-browser.info']), dict(lyrics=True), dict(metadataProbe=1),
                       dict(metadataProbe=False), dict(actions=['search', 'play'])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.verify('radio', dict(RADIO, browse=dict(RADIO['browse'], **change)))
        for change in [dict(remote={}), dict(maintenance=['updates']), dict(pages=[]),
                       dict(messages=dict(add=['添加', 'Add'], hostHint=['', '']))]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.verify('radio', dict(RADIO, editor=dict(RADIO['editor'], **change)))

    def test_lyrics_packages_only_declare_ui_and_lyric_search(self):
        for arch in service.MACHINES:
            self.verify('lyrics', LYRICS, arch)
        with self.assertRaisesRegex(ValueError, 'unexpected'):
            self.verify('lyrics', LYRICS, **{f'lyrics/{name}': b'not for 0.1.0' for name in service.PAGES})
        with self.assertRaises(ValueError):
            self.verify('lyrics', LYRICS, **{'lyrics/README.md': b''})
        for change in [dict(id='tech.yunn.netease'), dict(name='other'), dict(version='0.1.1'),
                       dict(protocol=2.0), dict(request=['ui', 'search']), dict(settings=[{}]),
                       dict(lyricSearch=None), dict(lyricSearch=dict(version=1, sources=[])),
                       dict(browse={}), dict(autoHosts={}), dict(editor={}), dict(sha256='other')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                service.check_manifest(dict(LYRICS, **change), 'lyrics', '0.1.0')
        for field in LYRICS:
            with self.subTest(field=field), self.assertRaises(ValueError):
                service.check_manifest({k: v for k, v in LYRICS.items() if k != field}, 'lyrics', '0.1.0')
        for slug in ('lx', 'mygo'):
            manifest = dict(LYRICS, id='tech.yunn.' + slug, name=service.PROFILES[slug]['name'])
            with self.assertRaises(ValueError):
                service.check_manifest(manifest, slug, '0.1.0')

    def test_lyrics_release_pins_four_sources_and_each_host_list(self):
        first, *rest = LYRIC_SOURCES
        fifth = dict(key='other', label=['其他', 'Other'], hosts=['other.example.org'])
        for sources in [rest, LYRIC_SOURCES + [fifth], [dict(first, key='other'), *rest],
                        [dict(first, label=rest[0]['label']), *rest],
                        [dict(first, hosts=rest[0]['hosts']), *rest],
                        [dict(first, hosts=first['hosts'] + fifth['hosts']), *rest],
                        [first, dict(rest[0], hosts=rest[0]['hosts'][:1]), *rest[1:]]]:
            search = dict(version=1, sources=sources)
            service.check_lyric_search(search)  # Valid protocol, not this release's approved sources.
            with self.subTest(sources=sources), self.assertRaisesRegex(ValueError, 'unexpected lyric sources'):
                self.verify('lyrics', dict(LYRICS, lyricSearch=search))

    def test_lyric_search_bounds_and_exact_fields(self):
        sources = [dict(LYRIC_SOURCES[0], key=f'source_{i}-a'.ljust(32, 'x'),
                        hosts=[f'host{j}.s{i}.example.org' for j in range(8)]) for i in range(16)]
        service.check_lyric_search(dict(version=1, sources=sources))
        for change in [dict(version=True), dict(version=1.0), dict(version=2), dict(extra=True),
                       dict(sources=[]), dict(sources={}), dict(sources=[None]),
                       dict(sources=sources + [LYRIC_SOURCES[0]]), dict(sources=[LYRIC_SOURCES[0]] * 2)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                service.check_lyric_search(dict(LYRICS['lyricSearch'], **change))

    def test_lyric_search_rejects_invalid_sources(self):
        keys = ['', 'x' * 33, 'X', 'aB', '1a', '_a', 'a.b', '中', 'enabled', 'lrclib',
                'extra', 'auto', 'prototype', 'constructor', None]
        labels = ['Name', ['中'], ['中', 'en', 'other'], [' ', 'en'], ['中', ''], ['中', 1],
                  ['中' * 54, 'en'], ['中', 'a / b'], ['中', 'a\nb']]
        hosts = [[], 'music.163.com', [None], ['a.example.org'] * 2, [f'h{i}.example.org' for i in range(9)]]
        hosts.extend([host] for host in ['*.example.org', 'https://example.org', 'host/path.org',
                                         'host.org:443', 'host.org.', 'Example.org', '127.0.0.1', 'localhost',
                                         'a..org', 'a-.org', '-a.org', 'a_b.org', 'a' * 64 + '.org',
                                         ('a' * 63 + '.') * 4 + 'org'])
        for field, values in [('key', keys), ('label', labels), ('hosts', hosts), ('extra', [True])]:
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    source = dict(LYRIC_SOURCES[0], **{field: value})
                    service.check_lyric_search(dict(version=1, sources=[source]))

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

        nodes = hosts['media'] + [f'm{i}.music.126.net' for i in (703, 803, 704, 804)]
        with self.assertRaises(ValueError):
            service.check_manifest(dict(manifest, autoHosts=dict(hosts, media=nodes)), slug, number)
        current = dict(manifest, version='0.2.2', autoHosts=dict(hosts, media=nodes))
        service.check_manifest(current, slug, '0.2.2')
        for invalid in (hosts['media'], nodes + ['m705.music.126.net'], nodes[:-1] + ['*.music.126.net']):
            with self.assertRaises(ValueError):
                service.check_manifest(dict(current, autoHosts=dict(hosts, media=invalid)), slug, '0.2.2')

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


class NativePagesTest(unittest.TestCase):
    @patch('service.check_core')
    def test_only_native_market_releases_defer_image_gate_until_after_packaging(self, gate):
        for tag, core in [('radio-v0.2.2', '0.3.69'), ('lyrics-v0.1.1', '0.3.70'),
                          ('lyricstyles-v0.1.0', '0.3.70'), ('players-v0.1.0', '0.3.71')]:
            self.env['TAG'] = tag
            gate.reset_mock()
            with patch('service.subprocess.check_output', return_value=''):
                self.command('resolve', 'publish')
            gate.assert_not_called()
            self.command('core-ready', 'publish')
            gate.assert_called_once()
            self.assertEqual(gate.call_args.args[0]['core'], core)
            with self.assertRaisesRegex(ValueError, 'not a native catalog'):
                self.command('core-ready', 'check')

    def test_versions_only_increase_and_legacy_renewals_do_not_gain_pages(self):
        for slug, first, old in [('lx', '1.2.3', '1.2.2'), ('mygo', '0.1.2', '0.1.1'),
                                 ('netease', '0.2.3', '0.2.2'), ('musicnest', '0.1.1', '0.1.0'),
                                 ('radio', '0.2.1', '0.2.0'), ('lyrics', '0.1.1', '0.1.0')]:
            tag = f'{slug}-v{first}'
            for mode in ('check', 'publish', 'renew'):
                if slug == 'musicnest' and mode == 'renew':
                    continue
                _, _, profile = service.resolve(tag, SOURCE, mode)
                self.assertTrue(profile['native'])
                self.assertEqual(profile['core'], '0.3.70' if slug == 'lyrics' else '0.3.69')
                self.assertNotIn('native', service.resolve(f'{slug}-v{old}', SOURCE, mode)[2])
            service.check_new_release(slug, first, [f'{slug}-v{old}', 'other-v99.0.0'])
            for rejected in [tag, f'{slug}-v3.0.0']:
                with self.assertRaisesRegex(ValueError, 'increase'):
                    service.check_new_release(slug, first, [rejected])
            with self.assertRaisesRegex(ValueError, 'legacy'):
                service.check_new_release(slug, old, [])
        with self.assertRaisesRegex(ValueError, 'build range'):
            service.resolve('radio-v1.2.100000', SOURCE, 'check')
        self.assertTrue(service.has_pages('lyrics', '1.2.3'))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.tag = 'radio-v0.2.1'
        self.env = dict(TAG=self.tag, SOURCE=SOURCE, MODE='check', RUNNER_TEMP=tmp.name, RELEASE_DIR=tmp.name)
        self.pages = self.base/'pages'
        (self.pages/'radio').mkdir(parents=True)
        self.metadata = json.dumps(dict(RADIO, version='0.2.1')).encode()
        self.entries = {name: name.encode() for name in service.PAGES}
        for name, data in self.entries.items():
            (self.pages/'radio'/name).write_bytes(data)
        self.packer = b'throw Error("do not run")'
        pin = patch.object(service, 'PACK_SHA256', market.digest(self.packer))
        pin.start()
        self.addCleanup(pin.stop)

    def worker(self, arch='x86_64', **changes):
        slug = self.tag.split('-')[0]
        files = {'REVISION': (SOURCE+'\n').encode(), 'README.md': b'notes', 'pack.mjs': self.packer,
                 'worker': b'\x7fELF\x02\x01' + bytes(12) + service.MACHINES[arch].to_bytes(2, 'little'),
                 f'{slug}/README.md': b'notice', f'{slug}/manifest.json': self.metadata}
        files.update(changes)
        return self.archive(arch, files.items())

    def archive(self, arch, entries):
        file = self.base/f'{self.tag}-linux-{arch}.tar.gz'
        with tarfile.open(file, 'w:gz') as archive:
            for name, data in entries:
                item = tarfile.TarInfo('./' + name)
                if data is None:
                    item.type = tarfile.SYMTYPE
                    item.linkname = 'worker'
                    archive.addfile(item)
                else:
                    item.size = len(data)
                    archive.addfile(item, io.BytesIO(data))
        return file

    def command(self, command, mode, *args):
        with patch('service.sys.argv', ['service.py', command, *args]), \
                patch('service.os.environ', dict(self.env, MODE=mode)), \
                patch('sys.stdout', new_callable=io.StringIO) as output:
            service.main()
            return output.getvalue()

    def test_page_only_policy_has_no_worker_legacy_version_or_playback_slot(self):
        for slug, manifest, core, client in [('lyricstyles', STYLES, '0.3.70', '0.3.66'),
                                             ('players', PLAYERS, '0.3.71', '0.3.67')]:
            self.env['TAG'] = f'{slug}-v0.1.0'
            outputs = dict(line.split('=', 1) for line in self.command('resolve', 'check').splitlines())
            self.assertEqual(outputs['slug'], slug)
            self.assertEqual(outputs['title'], manifest['name'])
            for field in ('native', 'page_only', 'market'):
                self.assertEqual(outputs[field], 'true')
            self.assertEqual(outputs['packer'], '')
            self.assertNotIn('5001', outputs['notes'])
            self.assertIn('Core ≥ ' + core, outputs['notes'])
            self.assertIn('客户端 ≥ ' + client, outputs['notes'])
            for mode in ('check', 'publish', 'renew'):
                for number in ('0.0.99', '0.01.0', '0.1.100000'):
                    with self.assertRaises(ValueError):
                        service.resolve(f'{slug}-v{number}', SOURCE, mode)
                with self.assertRaisesRegex(ValueError, 'unsupported worker'):
                    self.command('worker', mode, 'x86_64')
                with self.assertRaises(ValueError):
                    self.command('reuse', mode)
            service.check_new_release(slug, '0.1.0', ['lyrics-v0.1.1'])
            with self.assertRaisesRegex(ValueError, 'increase'):
                service.check_new_release(slug, '0.1.0', [self.env['TAG']])

    def test_page_only_exact_manifest_and_mutually_exclusive_capabilities(self):
        for slug, manifest, field, other in [('lyricstyles', STYLES, 'lyricStyles', 'playerThemes'),
                                             ('players', PLAYERS, 'playerThemes', 'lyricStyles')]:
            service.check_manifest(manifest, slug, '0.1.0')
            for change in [dict(id=LYRICS['id']), dict(name=LYRICS['name']), dict(version='0.1.1'),
                           dict(protocol=2.0), dict(request=['ui', 'player.transport']), dict(settings=[{}]),
                           dict(lyricSearch=LYRICS['lyricSearch']), dict(browse={}), dict(editor=None),
                           dict(autoHosts={}), dict(native=[]), dict(sha256=''), dict(worker=False),
                           {field: None}, {field: {'version': 1, 'sources': []}}, {field: {'version': True}},
                           {field: {'version': 1.0}}, {field: {'version': 2}}, {other: {'version': 1}}]:
                with self.subTest(slug=slug, change=change), self.assertRaises(ValueError):
                    service.check_manifest(dict(manifest, **change), slug, '0.1.0')
            swapped = manifest.copy()
            swapped[other] = swapped.pop(field)
            with self.assertRaises(ValueError):
                service.check_manifest(swapped, slug, '0.1.0')
            with self.assertRaises(ValueError):
                service.check_manifest({**LYRICS, field: {'version': 1}}, 'lyrics', '0.1.0')

    def test_lyricstyles_page_only_archive(self):
        self.check_page_only_archive('lyricstyles', STYLES)

    def test_players_page_only_archive(self):
        self.check_page_only_archive('players', PLAYERS)

    @patch('service.subprocess.run')
    def check_page_only_archive(self, slug, manifest, verifier):
        self.env['TAG'] = self.tag = f'{slug}-v0.1.0'
        src = self.base/'services'/slug
        src.mkdir(parents=True)
        (src/'manifest.json').write_bytes(json.dumps(manifest).encode())
        (src/'README.md').symlink_to('manifest.json')
        with self.assertRaisesRegex(ValueError, 'README.md'):
            self.command('page-data', 'check', str(src.parent))
        (src/'README.md').unlink()
        (src/'README.md').write_bytes(b'notice')
        (self.pages/'radio').rename(self.pages/slug)
        self.command('page-data', 'check', str(src.parent))
        self.assertEqual({p.name for p in (self.base/'page-data').iterdir()}, {'manifest.json', 'README.md'})
        for extra in (self.base/'page-data/pack.mjs', self.pages/slug/'worker'):
            extra.write_bytes(b'extra')
            with self.assertRaisesRegex(ValueError, 'unexpected page-only inputs'):
                self.command('assemble', 'publish')
            extra.unlink()
        self.command('assemble', 'check')
        self.assertEqual(verifier.call_count, 2)
        self.assertEqual(verifier.call_args.args[0][5:], [self.pages/'pages.pub'])
        x86, arm = [self.base/f'{self.tag}-linux-{arch}.tar.gz' for arch in service.MACHINES]
        self.assertEqual(x86.read_bytes(), arm.read_bytes())
        with tarfile.open(x86) as tar:
            self.assertEqual({m.name: tar.extractfile(m).read() for m in tar}, {
                './REVISION': (SOURCE + '\n').encode(), f'./{slug}/README.md': b'notice',
                f'./{slug}/manifest.json': json.dumps(manifest).encode(),
                **{f'./{slug}/{k}': v for k, v in self.entries.items()}})
        for mode in ('publish', 'renew'):
            self.assertEqual(self.command('verify', mode), '')
            argv = verifier.call_args.args[0]
            self.assertEqual(argv[:4], [self.base/'page-tool/native-pages', 'verify', slug, '0.1.0'])
            self.assertEqual(len(argv), 5)
        with self.assertRaisesRegex(ValueError, 'original release'):
            self.command('assemble', 'renew')
        with self.assertRaisesRegex(ValueError, 'both architectures'):
            self.command('verify', 'publish', 'x86_64')
        (self.base/'page-data/README.md').write_bytes(b'different')
        arm.write_bytes(service.page_archive(self.base, slug, '0.1.0', SOURCE))
        with self.assertRaisesRegex(ValueError, 'archives differ'):
            self.command('verify', 'publish')
        arm.unlink()
        with self.assertRaisesRegex(ValueError, 'archive size or file'):
            self.command('verify', 'renew')

    def test_page_only_rejects_worker_packer_bad_metadata_or_incomplete_pair_before_verifier(self):
        for slug, manifest in [('lyricstyles', STYLES), ('players', PLAYERS)]:
            with self.subTest(slug=slug):
                self.check_invalid_page_archives(slug, json.dumps(manifest).encode())

    @patch('service.subprocess.run')
    def check_invalid_page_archives(self, slug, manifest, verifier):
        self.tag = f'{slug}-v0.1.0'
        valid = {'REVISION': (SOURCE + '\n').encode(), f'{slug}/README.md': b'notice',
                 f'{slug}/manifest.json': manifest, **{f'{slug}/{k}': v for k, v in self.entries.items()}}
        invalid = [[item for item in valid.items() if item[0] != missing] for missing in valid]
        invalid.append([*valid.items(), (f'{slug}/desktop.nshpkg', b'duplicate')])
        for key, data in [('pack.mjs', self.packer), ('worker', b'ELF'), ('README.md', b'extra'),
                          (f'{slug}/worker', b'ELF'), (f'{slug}/pages.pub', b'root'),
                          (f'{slug}/desktop.nshpkg', bytes(65537)), (f'{slug}/android.nshpkg', None),
                          (f'{slug}/README.md', bytes(1048577)), ('REVISION', b'b'*40 + b'\n'),
                          (f'{slug}/manifest.json', b' ' * 32768 + manifest),
                          (f'{slug}/manifest.json', b'{"settings": [],' + manifest[1:])]:
            invalid.append({**valid, key: data}.items())
        for entries in invalid:
            with self.assertRaises(ValueError):
                service.verify(self.archive('x86_64', entries), 'x86_64', SOURCE, slug, '0.1.0', tool='never')
        oversized = self.archive('x86_64', [(f'{slug}/README.md', bytes(4 << 20))])
        with self.assertRaisesRegex(ValueError, 'gzip framing or size'):
            service.verify(oversized, 'x86_64', SOURCE, slug, '0.1.0', tool='never')
        verifier.assert_not_called()

    @patch('service.subprocess.run')
    def test_lyrics_pair_preserves_search_only_and_never_advertises_reuse(self, verifier):
        self.env['TAG'] = self.tag = 'lyrics-v0.1.1'
        manifest = dict(LYRICS, version='0.1.1')
        self.metadata = json.dumps(manifest).encode()
        (self.pages/'radio').rename(self.pages/'lyrics')
        self.worker(**{'pack.mjs': b'unreviewed'})
        with self.assertRaisesRegex(ValueError, 'unreviewed operator packer'):
            self.command('worker', 'check', 'x86_64')
        for change in [dict(native=[]), dict(browse=RADIO['browse']), dict(editor={}), dict(autoHosts={}),
                       dict(request=['ui', 'player.transport']), dict(settings=[{}]),
                       dict(lyricSearch=dict(version=1, sources=LYRIC_SOURCES[:3]))]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                service.check_manifest(dict(manifest, **change), 'lyrics', '0.1.1')
        for arch in service.MACHINES:
            self.worker(arch)
            self.command('worker', 'check', arch)
        with self.assertRaisesRegex(ValueError, 'missing files'):
            self.command('verify', 'check')
        verifier.assert_not_called()
        self.command('assemble', 'check')
        self.assertEqual(verifier.call_count, 2)
        self.assertEqual(verifier.call_args.args[0][1:4], ['verify', 'lyrics', '0.1.1'])
        self.assertEqual(verifier.call_args.args[0][5:], [self.pages/'pages.pub'])
        self.assertEqual(self.command('verify', 'publish'), '')
        self.command('verify', 'renew')
        self.assertEqual(len(verifier.call_args.args[0]), 5)

    def test_reuse_only_explicit_older_market_native_versions(self):
        pins = ':x86_64=' + 'a'*64 + ',aarch64=' + 'b'*64
        for slug, floor in service.NATIVE_FROM.items():
            first = '.'.join(map(str, floor))
            self.assertEqual(service.reuse_request('', slug, first, 'publish'), (None, {}))
            with self.assertRaises(ValueError):
                service.reuse_request(first + pins, slug, first, 'check')
            if slug in ('musicnest', 'lyrics', 'lyricstyles', 'players'):
                for mode in ('check', 'publish'):
                    with self.assertRaises(ValueError):
                        service.reuse_request(first + pins, slug, '2.0.0', mode)
            else:
                self.assertEqual(service.reuse_request(first + pins, slug, '2.0.0', 'publish'),
                                 (first, {'x86_64': 'a'*64, 'aarch64': 'b'*64}))
        for invalid in [' ', 'latest'+pins, 'https://example.org/'+pins, '0.2.0'+pins, '0.2.3'+pins,
                        '0.2.1', '0.2.1'+pins[:-1], '0.2.1'+pins.upper(), '0.2.1'+pins+'\n',
                        '0.2.1'+pins.replace('b'*64, 'a'*64)]:
            with self.assertRaises(ValueError):
                service.reuse_request(invalid, 'radio', '0.2.2', 'check')
        for slug, mode in [('musicnest', 'publish'), ('lyrics', 'check'), ('radio', 'renew')]:
            with self.assertRaises(ValueError):
                service.reuse_request('0.2.1'+pins, slug, '0.2.2', mode)

    def test_reuse_requires_authentic_unexpired_unique_catalog_entry(self):
        sums = {arch: market.digest(arch.encode()) for arch in service.MACHINES}
        item = dict(slug='radio', version='0.2.1', id=RADIO['id'], name=RADIO['name'], digests=sums)
        path = self.base/'services-v2.json'

        def sign(items, expiry=4102444800):
            payload = json.dumps(dict(format='yunn.services.v1', revision=1, expires=expiry, items=items))
            # Disposable in-memory key only; verify with the real public catalog verifier.
            public, signature = subprocess.check_output(['node', '-e', '''
                const c = require('node:crypto'), {privateKey, publicKey} = c.generateKeyPairSync('ed25519');
                console.log(Buffer.from(publicKey.export({format:'jwk'}).x, 'base64url').toString('hex'),
                            c.sign(null, require('node:fs').readFileSync(0), privateKey).toString('hex'));
            '''], input=payload.encode()).decode().split()
            (self.base/'services.pub').write_text(public)
            path.write_text(json.dumps(dict(payload=payload, signature=signature)))

        sign([item])
        self.assertEqual(service.signed_digests(self.base, 'radio', '0.2.1'), sums)
        path.write_text(path.read_text().replace('0.2.1', '0.2.2'))
        with self.assertRaisesRegex(ValueError, 'signature'):
            service.signed_digests(self.base, 'radio', '0.2.2')
        for items in [[], [item, item], [dict(item, id='tech.yunn.lx')], [dict(item, version='0.2.0')],
                      [dict(item, digests={'x86_64': sums['x86_64']})]]:
            sign(items)
            with self.assertRaises(ValueError):
                service.signed_digests(self.base, 'radio', '0.2.1')
        sign([item], 1)
        with self.assertRaisesRegex(ValueError, 'expired'):
            service.signed_digests(self.base, 'radio', '0.2.1')

    @patch('service.signed_digests')
    @patch('service.subprocess.run')
    def test_reuse_offline_two_archives_no_fallback(self, run, catalog):
        archives, workers, pins = {}, {}, {}
        for arch in service.MACHINES:
            file = self.worker(arch)
            service.attach(file, 'radio', self.pages)
            archives[arch] = file.read_bytes()
            with tarfile.open(file) as package:
                workers[arch] = package.extractfile('./worker').read()
            pins[arch] = market.digest(workers[arch])

        def offline(argv, *, env, check):
            self.assertTrue(check)
            self.assertEqual(env, {})
            if argv[0] == 'curl':
                dest, url = argv[-2:]
                self.assertEqual(url, 'https://github.com/ca-x/yunn-plugins-releases/releases/download/'
                                      'radio-v0.2.1/' + dest.name)
                dest.write_bytes(archives[dest.name.split('-linux-')[1].split('.')[0]])
            else:
                self.assertEqual(argv[:-1], [self.base/'native-pages', 'verify', 'radio', '0.2.1'])
        run.side_effect = offline
        catalog.return_value = {a: market.digest(data) for a, data in archives.items()}
        self.env.update(TAG='radio-v0.2.2', REUSE_WORKER='0.2.1:x86_64='+pins['x86_64']+',aarch64='+pins['aarch64'])
        out = self.base/'reused-workers'
        with self.assertRaisesRegex(ValueError, 'worker SHA'):
            service.reuse_workers('radio', '0.2.1', dict(pins, aarch64=pins['x86_64']), self.base)
        old = archives['aarch64']
        archives['aarch64'] = b'not a gzip file'
        with self.assertRaisesRegex(ValueError, 'signed catalog'):
            self.command('reuse', 'check')
        other = self.worker('aarch64', REVISION=b'b'*40+b'\n')
        service.attach(other, 'radio', self.pages)
        for wrong, message in [(archives['x86_64'], 'architecture'), (other.read_bytes(), 'inconsistent'),
                               (self.worker('aarch64').read_bytes(), 'missing files')]:
            archives['aarch64'] = wrong
            catalog.return_value['aarch64'] = market.digest(wrong)
            with self.assertRaisesRegex(ValueError, message):
                self.command('reuse', 'check')
        archives['aarch64'] = old
        catalog.return_value['aarch64'] = market.digest(old)
        self.assertFalse(out.exists())
        output = self.command('reuse', 'check')
        self.assertEqual({f.name: f.read_bytes() for f in out.iterdir()}, workers)
        self.assertEqual(output, 'contract=' + service.contract(self.metadata) + '\n')
        self.env['REUSE_CONTRACT'] = service.contract(self.metadata)
        self.tag = self.env['TAG']
        self.metadata = json.dumps(dict(RADIO, version='0.2.2'), sort_keys=True).encode()
        run.side_effect = None
        for arch in workers:
            self.worker(arch, worker=(out/arch).read_bytes())
            self.command('worker', 'publish', arch)
        self.command('assemble', 'check')
        self.assertIn('reuse_worker=' + self.env['REUSE_WORKER'].replace('0.2.1', '0.2.2'),
                      self.command('verify', 'publish'))
        service.attach(self.worker(worker=workers['x86_64'] + b'!'), 'radio', self.pages)
        with self.assertRaisesRegex(ValueError, 'worker SHA'):
            self.command('verify', 'publish')
        self.worker(**{'radio/manifest.json': self.metadata.replace(b'Playback permissions', b'New text')})
        with self.assertRaisesRegex(ValueError, 'contract changed'):
            self.command('worker', 'check', 'x86_64')
        self.worker()
        del self.env['REUSE_CONTRACT']
        with self.assertRaisesRegex(ValueError, 'contract changed'):
            self.command('worker', 'publish', 'x86_64')

    def test_reuse_contract_only_excludes_top_level_version(self):
        metadata = b'{"version":"1.0.0","browse":{"version":1,"hosts":["a","b"],"lyrics":true}}'
        expected = service.contract(metadata)
        self.assertEqual(service.contract(metadata.replace(b'1.0.0', b'1.0.1')), expected)
        for before, after in [(b':1,', b':2,'), (b'"a","b"', b'"b","a"'), (b'true', b'1')]:
            self.assertNotEqual(service.contract(metadata.replace(before, after)), expected)
        for invalid in [b'{"version":"1","x":1,"x":2}', b'{"version":"2","x":1.0}']:
            with self.assertRaises(ValueError):
                service.contract(invalid)

    @patch('service.subprocess.run')
    def test_join_same_pair_and_limit_disposable_root_to_check(self, verifier):
        def validate(argv, *, env, check):
            self.assertTrue(check)
            self.assertEqual(env, {})
            self.assertEqual(argv[:4], [self.base/'page-tool/native-pages', 'verify', 'radio', '0.2.1'])
            self.assertEqual({f.name: f.read_bytes() for f in Path(argv[4]).iterdir()}, self.entries)
        verifier.side_effect = validate
        for arch in service.MACHINES:
            file = self.worker(arch)
            service.verify(file, arch, SOURCE, 'radio', '0.2.1', worker_only=True)
        self.command('assemble', 'check')
        self.assertEqual(verifier.call_count, 2)
        self.assertEqual(verifier.call_args.args[0][5:], [self.pages/'pages.pub'])
        for mode in ['publish', 'renew']:
            self.command('verify', mode)
            self.assertEqual(len(verifier.call_args.args[0]), 5)
        with self.assertRaisesRegex(ValueError, 'original release'):
            self.command('assemble', 'renew')
        # Different but separately verifiable host pairs must never ship.
        (self.pages/'radio'/service.PAGES[0]).write_bytes(b'another signed build')
        service.attach(self.worker('aarch64'), 'radio', self.pages)
        verifier.side_effect = None
        with self.assertRaisesRegex(ValueError, 'differ between architectures'):
            self.command('verify', 'publish')

    @patch('service.subprocess.run')
    def test_boundaries_before_page_verification(self, verifier):
        pair = {f'radio/{name}': data for name, data in self.entries.items()}
        for change in [{}, {'radio/android.nshpkg': b'only'}, {**pair, 'desktop.nshpkg': b'misplaced'},
                       {**pair, 'pack.mjs': b'not reviewed'}, {**pair, 'radio/android.nshpkg': None},
                       {**pair, 'radio/android.nshpkg': bytes(65537)}, {**pair, 'radio/README.md': bytes(1048577)},
                       {**pair, 'radio/manifest.json': json.dumps(dict(RADIO, native=[], version='0.2.1')).encode()}]:
            with self.assertRaises(ValueError):
                service.verify(self.worker(**change), 'x86_64', SOURCE, 'radio', '0.2.1', tool='never')
        with self.assertRaises(ValueError):
            service.verify(self.worker(**pair), 'x86_64', SOURCE, 'radio', '0.2.1', worker_only=True)
        file = self.worker(**pair)
        with self.assertRaisesRegex(ValueError, 'missing trusted'):
            service.verify(file, 'x86_64', SOURCE, 'radio', '0.2.1')
        file.write_bytes(file.read_bytes() * 2)
        with self.assertRaisesRegex(ValueError, 'gzip framing'):
            service.verify(file, 'x86_64', SOURCE, 'radio', '0.2.1', tool='never')
        verifier.assert_not_called()
