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
LYRIC_SOURCES = [
    dict(key='netease', label=['网易云音乐', 'NetEase Cloud Music'], hosts=['music.163.com']),
    dict(key='qq', label=['QQ 音乐', 'QQ Music'], hosts=['c.y.qq.com', 'u.y.qq.com']),
    dict(key='kuwo', label=['酷我音乐', 'Kuwo Music'], hosts=['search.kuwo.cn', 'www.kuwo.cn']),
    dict(key='kugou', label=['酷狗音乐', 'Kugou Music'],
         hosts=['songsearch.kugou.com', 'krcs.kugou.com', 'lyrics.kugou.com']),
]
LYRICS = dict(id='tech.yunn.lyrics', name='附加歌词源 / Additional lyric sources', version='0.1.0',
              protocol=2, request=['ui'], settings=[], lyricSearch=dict(version=1, sources=LYRIC_SOURCES))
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
                                   ('lyrics', '0.3.54', 'README.md'), ('radio', '0.3.63', 'README.md')]:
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
                           ('radio', '0.3.63')]:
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
        for tag in ('lyrics-v0.1.0', 'netease-v0.1.1', 'radio-v0.1.0'):
            with patch('service.os.environ', dict(TAG=tag, SOURCE=SOURCE, MODE='renew')), \
                    patch('sys.stdout', new_callable=io.StringIO) as output:
                service.main()
            result = dict(line.split('=', 1) for line in output.getvalue().splitlines())
            self.assertEqual(result['market'], 'true')
            core = '0.3.63' if tag.startswith('radio-') else '0.3.54'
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
