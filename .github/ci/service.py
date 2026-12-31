"""Public release policy. Inspect archives as data; never import their pack.mjs."""
import gzip
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

from market import require, version

PROFILES = json.loads(Path(__file__).with_name('service-profiles.json').read_bytes())
MACHINES = {'x86_64': 62, 'aarch64': 183}  # Linux ELF e_machine


def resolve(tag, source, mode):
    slug, _, number = tag.partition('-')
    require(slug in PROFILES and max(version(number)) < 2**32, 'invalid service tag')
    require(re.fullmatch('[0-9a-f]{40}', source), 'expected full source revision')
    profile = PROFILES[slug]
    if slug == 'netease' and version(number) < (0, 1, 1):
        profile = dict(profile, core='0.3.52', notes='原生搜索、播放及同步歌词，仅限有权访问的匿名免费内容。')
    if slug == 'netease' and version(number) >= (0, 2, 0):
        profile = dict(profile, core='0.3.64', notes='支持云盘、喜欢的音乐及创建和收藏的歌单。管理员可单独开启个人曲库共享，默认关闭。播放仍受平台授权限制。')
    if slug == 'netease' and version(number) >= (0, 2, 1):
        profile = dict(profile, core='0.3.65', notes='先升级 Core，再更新插件。支持 v1 登录点播及平台实际返回的 MP3、FLAC 整曲，修正云盘和歌单预检误判。')
    if slug == 'netease' and version(number) >= (0, 2, 2):
        profile = dict(profile, core='0.3.68', notes='请先升级 Core。修正登录点播和云盘预检误判，支持更多精确媒体域名、无后缀上传及最大 128 MiB 的个人云盘原曲。仍以平台当次授权为准。')
    if slug == 'radio' and version(number) >= (0, 2, 0):
        profile = dict(profile, core='0.3.64', notes='支持多条件筛选、排序和收藏。搜索条件发送至 Radio Browser。播放需授权，HTTP 需额外启用，HLS 由 Core 中转。')
    require(mode in ('check', 'publish', 'renew'), 'invalid service mode')
    require(mode != 'renew' or profile['market'], 'templates have no catalog entry to renew')
    return slug, number[1:], profile


def check_core(profile):
    # Match the Core publisher's anonymous multi-platform visibility check.
    if not (profile.get('lyrics') or 'lyricSearch' in profile or 'radioDirectoryHosts' in profile):
        return
    image = 'ghcr.io/ca-x/yunn-core:' + profile['core']
    with tempfile.TemporaryDirectory() as config:
        raw = subprocess.check_output(['docker', 'manifest', 'inspect', image],
                                      env=dict(os.environ, DOCKER_CONFIG=config))
    platforms = [m['platform'] for m in json.loads(raw)['manifests']]
    require(sorted(p['architecture'] for p in platforms if p['os'] == 'linux') == ['amd64', 'arm64'],
            f'publish both Linux architectures of {image} first')


def valid_lyric_host(host):
    # Exact DNS names only: no URL, wildcard, IP literal or playback policy token.
    return (isinstance(host, str) and len(host) <= 253
            and re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}', host) is not None)


def valid_lyric_label(text):
    return (isinstance(text, str) and text.strip() != '' and len(text.encode('utf-8')) <= 160
            and ' / ' not in text and not re.search(r'[\x00-\x1f\x7f-\x9f]', text))


def check_lyric_search(search):
    require(isinstance(search, dict) and set(search) == {'version', 'sources'}
            and type(search['version']) is int and search['version'] == 1, 'expected lyricSearch v1')
    sources = search['sources']
    require(isinstance(sources, list) and 1 <= len(sources) <= 16, 'expected 1–16 lyric sources')
    keys = {'enabled', 'lrclib', 'extra', 'auto', 'prototype', 'constructor'}
    for source in sources:
        require(isinstance(source, dict) and set(source) == {'key', 'label', 'hosts'}, 'invalid lyric source')
        key, label, hosts = source['key'], source['label'], source['hosts']
        require(isinstance(key, str) and re.fullmatch('[a-z][a-z0-9_-]{0,31}', key)
                and key not in keys, 'invalid, reserved or duplicate lyric source key')
        keys.add(key)
        require(isinstance(label, list) and len(label) == 2 and all(map(valid_lyric_label, label)),
                'expected bilingual lyric label')
        require(isinstance(hosts, list) and 1 <= len(hosts) <= 8 and all(map(valid_lyric_host, hosts))
                and len(set(hosts)) == len(hosts), 'invalid or duplicate lyric source hosts')


def check_radio(manifest, hosts):
    # Directory access is not a grant for any of the stations' media hosts.
    require(set(manifest) == {'id', 'name', 'version', 'protocol', 'request', 'settings', 'editor', 'browse'}
            and manifest['request'] == ['ui'] and manifest['settings'] == [], 'expected radio service')
    browse = manifest['browse']
    require(isinstance(browse, dict) and set(browse) == {'actions', 'hosts', 'metadataProbe'}
            and browse['actions'] == ['search'] and browse['hosts'] == hosts
            and browse['metadataProbe'] is True, 'unexpected radio directory or capabilities')

    def text_pair(pair, limit=512):
        return (isinstance(pair, list) and len(pair) == 2
                and all(isinstance(s, str) and s.strip() and len(s.encode('utf-8')) <= limit
                        and not re.search(r'[\x00-\x1f\x7f-\x9f]', s) for s in pair))

    editor = manifest['editor']
    require(isinstance(editor, dict) and set(editor) == {'pages', 'groups', 'maintenance', 'messages'}
            and editor['groups'] == [] and editor['maintenance'] == ['permissions']
            and isinstance(editor['messages'], dict) and set(editor['messages']) == {'add', 'hostHint'}
            and all(text_pair(pair) for pair in editor['messages'].values())
            and isinstance(editor['pages'], list)
            and all(isinstance(p, dict) and set(p) == {'view', 'title', 'description'}
                    and text_pair(p['title'], 160) and text_pair(p['description']) for p in editor['pages'])
            and [p['view'] for p in editor['pages']] == ['sources', 'import', 'guide'],
            'unexpected radio editor or permissions')


def check_manifest(manifest, slug, number):
    profile = PROFILES[slug]
    require(isinstance(manifest, dict) and manifest.get('id') == 'tech.yunn.' + slug
            and manifest.get('name') == profile['name'] and manifest.get('version') == number
            and type(manifest.get('protocol')) is int
            and manifest['protocol'] == 2, 'wrong service manifest')
    if 'lyricSearch' in profile:
        # Standalone candidate search is not a playback service with browse.lyrics.
        require(set(manifest) == {'id', 'name', 'version', 'protocol', 'request', 'settings', 'lyricSearch'}
                and manifest['request'] == ['ui'] and manifest['settings'] == [], 'expected lyrics-only manifest')
        check_lyric_search(manifest['lyricSearch'])
        require(manifest['lyricSearch'] == profile['lyricSearch'], 'unexpected lyric sources, labels or hosts')
        return
    require('lyricSearch' not in manifest, 'unexpected lyricSearch on playback service')
    if slug == 'radio':
        check_radio(manifest, profile['radioDirectoryHosts'])
        return
    if not profile.get('lyrics'):
        return
    browse = manifest['browse']
    fields = {'id', 'name', 'version', 'protocol', 'request', 'settings', 'editor', 'browse'}
    if slug == 'netease' and version('v' + number) >= (0, 1, 1):
        fields.add('autoHosts')
        nodes = (7, 8, 10, 701, 801)
        if version('v' + number) >= (0, 2, 2):
            nodes += (703, 803, 704, 804)
        require(manifest.get('autoHosts') == {
            'api': ['music.163.com'],
            'media': [f'm{i}.music.126.net' for i in nodes],
        }, 'unexpected NetEase playback domains')
        require(manifest.get('editor', {}).get('messages', {}).get('account') == [
            '扫码登录网易云音乐', 'Scan to sign in to NetEase Cloud Music'
        ], 'missing NetEase sign-in declaration')
    require(set(manifest) <= fields
            and set(browse) <= {'actions', 'hosts', 'lyrics', 'metadataProbe'}
            and browse.get('lyrics') is True and browse['actions'] == ['search']
            and manifest['request'] == ['ui'], 'expected lyrics service')
    if slug == 'netease':
        require(browse['hosts'] == ['music.163.com'] and browse.get('metadataProbe') is True
                and manifest['settings'] == [], 'invalid NetEase host or configuration')
    elif slug == 'musicnest':
        field, = manifest['settings']
        require(not profile['market'] and browse['hosts'] == [] and field['key'] == 'host'
                and field['type'] == 'choice' and field['options'] == [], 'expected unbound MusicNest template')


def verify(file, arch, source, slug, number):
    require(0 < file.stat().st_size <= 4 << 20, 'invalid archive size')
    with gzip.open(file, 'rb') as compressed:
        raw = compressed.read((80 << 20) + 1)
    require(len(raw) <= 80 << 20, 'oversized archive')
    manifest = f'{slug}/manifest.json'
    expected = {'worker', 'README.md', 'pack.mjs', 'REVISION', manifest, f"{slug}/{PROFILES[slug]['notice']}"}
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as archive:
        for member in archive:
            if member.isdir() and member.name in ('.', './' + slug):
                continue
            path = member.name.removeprefix('./')
            require(member.isfile() and member.size > 0 and path in expected, 'unexpected or empty member')
            expected.remove(path)
            if path == 'worker':
                header = archive.extractfile(member).read(20)
                require(member.size <= 64 << 20 and header.startswith(b'\x7fELF\x02\x01')
                        and header[18:20] == MACHINES[arch].to_bytes(2, 'little'), 'wrong worker architecture')
            elif path == 'REVISION':
                require(archive.extractfile(member).read() == (source + '\n').encode(), 'wrong revision')
            elif path == manifest:
                require(member.size <= 32768, 'oversized manifest')
                check_manifest(json.load(archive.extractfile(member)), slug, number)
    require(not expected, f'missing files: {sorted(expected)}')


def main():
    env = os.environ
    tag, source, mode = env['TAG'], env['SOURCE'], env['MODE']
    slug, number, profile = resolve(tag, source, mode)
    if sys.argv[1] == 'resolve':
        if mode == 'publish':
            check_core(profile)
        slot = '' if 'lyricSearch' in profile else '，授权槽 5001'
        notes = f"Core ≥ {profile['core']}{slot}。{profile['notes']}"
        if profile['market']:
            notes += '经独立签发后可从韵声插件市场安装。'
        outputs = dict(slug=slug, version=number, notice=profile['notice'], notes=notes,
                       title=profile.get('title', profile['name']), market=json.dumps(profile['market']))
        for key, value in outputs.items():
            print(f'{key}={value}')
    elif sys.argv[1] == 'verify':
        for arch in sys.argv[2:] or MACHINES:
            require(arch in MACHINES, 'unsupported architecture')
            verify(Path(env['RELEASE_DIR'])/f'{tag}-linux-{arch}.tar.gz', arch, source, slug, number)
    else:
        raise ValueError('unknown command')


if __name__ == '__main__':
    main()
