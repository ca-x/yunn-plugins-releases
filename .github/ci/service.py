"""Public release policy. Inspect archives as data; never import their pack.mjs."""
from dataclasses import dataclass, field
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
import time
import zlib

from market import VERSION, digest, require, verify as verify_signature, version

PROFILES = json.loads(Path(__file__).with_name('service-profiles.json').read_bytes())
MACHINES = {'x86_64': 62, 'aarch64': 183}  # Linux ELF e_machine
NATIVE_FROM = {'netease': (0, 2, 3), 'lx': (1, 2, 3), 'mygo': (0, 1, 2),
               'musicnest': (0, 1, 1), 'radio': (0, 2, 1), 'lyrics': (0, 1, 1),
               'lyricstyles': (0, 1, 0), 'players': (0, 1, 0)}
PAGE_CAPABILITIES = frozenset({'lyricStyles', 'playerThemes'})
PAGES = ('desktop.nshpkg', 'android.nshpkg')
# Operators run this file with their own key. Review changes here before shipping.
PACK_SHA256 = 'b1af28b1bbb580b86a72de2cae9620867400129f4fee363335e97270b23363ce'


def has_pages(slug, number):
    return slug in NATIVE_FROM and version('v' + number) >= NATIVE_FROM[slug]


def page_only(slug):
    return not PAGE_CAPABILITIES.isdisjoint(PROFILES[slug])


def resolve(tag, source, mode):
    slug, _, number = tag.partition('-')
    require(slug in PROFILES and max(version(number)) < 2**32, 'invalid service tag')
    require(re.fullmatch('[0-9a-f]{40}', source), 'expected full source revision')
    profile = PROFILES[slug]
    require(not page_only(slug) or has_pages(slug, number[1:]), 'page-only service has no legacy releases')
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
    if has_pages(slug, number[1:]):
        require(max(version(number)) < 100_000, 'version exceeds native build range')
        if page_only(slug):
            profile = dict(profile, native=True)
        elif 'lyricSearch' in profile:
            profile = dict(profile, core='0.3.70', native=True,
                           notes='桌面和 Android 客户端 ≥ 0.3.66 支持原生歌词版本选择页。' + profile['notes'])
        else:
            profile = dict(profile, core='0.3.69', native=True,
                           notes='含桌面和 Android 原生扩展页。' + profile['notes'])
    require(mode in ('check', 'publish', 'renew'), 'invalid service mode')
    require(mode != 'renew' or profile['market'], 'templates have no catalog entry to renew')
    return slug, number[1:], profile


def check_core(profile):
    # Match the Core publisher's anonymous multi-platform visibility check.
    if not (profile.get('native') or profile.get('lyrics') or 'lyricSearch' in profile
            or not PAGE_CAPABILITIES.isdisjoint(profile) or 'radioDirectoryHosts' in profile):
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
            and manifest['protocol'] == 2 and 'native' not in manifest, 'wrong service manifest')
    if page_only(slug):
        # The trusted profile selects exactly one capability, never the private manifest.
        capability, = PAGE_CAPABILITIES.intersection(profile)
        require(has_pages(slug, number) and max(version('v' + number)) < 100_000
                and set(manifest) == {'id', 'name', 'version', 'protocol', 'request', 'settings', capability}
                and manifest['request'] == ['ui'] and manifest['settings'] == []
                and manifest[capability] == profile[capability]
                and type(manifest[capability]['version']) is int, f'expected page-only {capability} v1 manifest')
        return
    require(PAGE_CAPABILITIES.isdisjoint(manifest), 'unexpected page-only capability on worker service')
    if 'lyricSearch' in profile:
        # Both the original worker and the native picker are independent of playback.
        require(set(manifest) == {'id', 'name', 'version', 'protocol', 'request', 'settings', 'lyricSearch'}
                and manifest['request'] == ['ui'] and manifest['settings'] == [], 'expected lyrics-only manifest')
        check_lyric_search(manifest['lyricSearch'])
        require(manifest['lyricSearch'] == profile['lyricSearch'], 'unexpected lyric sources, labels or hosts')
        return
    if has_pages(slug, number):
        browse = manifest.get('browse')
        require(set(manifest) <= {'id', 'name', 'version', 'protocol', 'request', 'settings', 'browse', 'editor', 'autoHosts'}
                and manifest.get('request') == ['ui'] and isinstance(manifest.get('settings'), list)
                and isinstance(browse, dict) and browse.get('actions') == ['search']
                and isinstance(browse.get('hosts'), list) and (slug == 'musicnest' or 1 <= len(browse['hosts']) <= 16),
                'native page requires a UI playback service')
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


def read_archive(file, archive_sha=None, *, pure=False):
    require(file.is_file() and not file.is_symlink() and 0 < file.stat().st_size <= 4 << 20,
            'invalid archive size or file')
    # Like Core, accept one complete gzip member. Reject hidden GNU/PAX/sparse
    # headers before tarfile has an opportunity to expand or alias paths.
    compressed = file.read_bytes()
    if archive_sha is not None:
        require(digest(compressed) == archive_sha, 'archive does not match signed catalog')
    decoder = zlib.decompressobj(wbits=31)
    limit = (4 if pure else 80) << 20
    raw = decoder.decompress(compressed, limit + 1)
    require(decoder.eof and not decoder.unused_data and len(raw) <= limit, 'invalid gzip framing or size')
    offset = 0
    for _ in range(64):
        header = raw[offset:offset+512]
        if header == bytes(512):
            break
        member = tarfile.TarInfo.frombuf(header, 'utf-8', 'strict')
        require((member.type == tarfile.DIRTYPE and member.size == 0) or
                (member.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and 0 < member.size <= 64 << 20),
                'unexpected tar entry')
        offset += 512 + ((member.size + 511) // 512) * 512
    padding = len(raw) - offset
    require(1024 <= padding <= (64 << 10) + 512 and padding % 512 == 0 and not any(raw[offset:]),
            'unexpected tar padding')
    return io.BytesIO(raw)


def bounded_file(path, limit):
    require(not path.parent.is_symlink() and path.is_file() and not path.is_symlink()
            and 0 < path.stat().st_size <= limit, f'invalid or oversized {path.name}')
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    require(0 < len(data) <= limit, f'invalid or oversized {path.name}')
    return data


def add_file(archive, name, data):
    member = tarfile.TarInfo('./' + name)
    member.size = len(data)
    archive.addfile(member, io.BytesIO(data))


def add_pages(archive, slug, pages):
    for name in PAGES:
        add_file(archive, f'{slug}/{name}', bounded_file(pages/slug/name, 65536))


def attach(file, slug, pages):
    """Join the worker and page builds in a disposable directory, without extracting either."""
    require(not page_only(slug), 'cannot attach a worker to a page-only service')
    raw = read_archive(file)
    with tarfile.open(fileobj=raw, mode='a') as archive:
        add_pages(archive, slug, pages)
    file.write_bytes(gzip.compress(raw.getvalue(), mtime=0))


def page_data(directory, slug, number):
    require(page_only(slug), 'expected a page-only service')
    metadata = bounded_file(directory/'manifest.json', 32768)
    check_manifest(strict_json(metadata.decode('utf-8')), slug, number)
    return {'manifest.json': metadata, 'README.md': bounded_file(directory/'README.md', 1 << 20)}


def page_archive(temp, slug, number, source):
    """One architecture-independent archive, with no private build scripts or executable."""
    data = page_data(temp/'page-data', slug, number)
    for directory, names in [(temp/'page-data', data), (temp/'pages'/slug, PAGES)]:
        require(not directory.is_symlink() and directory.is_dir()
                and {p.name for p in directory.iterdir()} == set(names), 'unexpected page-only inputs')
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        add_file(archive, 'REVISION', (source + '\n').encode())
        for name, payload in data.items():
            add_file(archive, f'{slug}/{name}', payload)
        add_pages(archive, slug, temp/'pages')
    return gzip.compress(raw.getvalue(), mtime=0)


@dataclass(frozen=True)
class Release:
    manifest: bytes
    pages: dict
    revision: bytes
    worker: bytes | None = field(compare=False, repr=False)  # architecture-specific


def verify(file, arch, source, slug, number, *, tool=None, dev_root=None, worker_only=False, archive_sha=None):
    native = has_pages(slug, number)
    pure = page_only(slug)
    require(not pure or (native and not worker_only and source is not None), 'expected a page-only release')
    # Historical REVISION is authenticated by the signed archive, not the new private tag.
    require(source is not None or (archive_sha and native and not worker_only and dev_root is None),
            'historical release requires a pinned native archive')
    manifest = f'{slug}/manifest.json'
    expected = {'REVISION', manifest, f"{slug}/{PROFILES[slug]['notice']}"}
    worker = None
    if not pure:
        expected.update(('worker', 'README.md', 'pack.mjs'))
    pages = {}
    if native and not worker_only:
        expected.update(f'{slug}/{name}' for name in PAGES)
    with tarfile.open(fileobj=read_archive(file, archive_sha, pure=pure), mode='r:') as archive:
        for member in archive:
            if not pure and member.isdir() and member.name in ('.', './' + slug):
                continue
            path = member.name.removeprefix('./')
            require(member.type in (tarfile.REGTYPE, tarfile.AREGTYPE) and member.size > 0
                    and path in expected, 'unexpected or empty member')
            expected.remove(path)
            require(path == 'worker' or member.size <= 1 << 20, 'oversized non-worker file')
            if path == 'worker':
                worker = archive.extractfile(member).read()
                require(member.size <= 64 << 20 and worker.startswith(b'\x7fELF\x02\x01')
                        and worker[18:20] == MACHINES[arch].to_bytes(2, 'little'), 'wrong worker architecture')
            elif path == 'REVISION':
                revision = archive.extractfile(member).read()
                require(re.fullmatch(rb'[0-9a-f]{40}\n', revision) and
                        (source is None or revision == (source + '\n').encode()), 'wrong revision')
            elif path == 'pack.mjs' and native:
                require(digest(archive.extractfile(member).read()) == PACK_SHA256, 'unreviewed operator packer')
            elif path == manifest:
                require(member.size <= 32768, 'oversized manifest')
                metadata = archive.extractfile(member).read()
                check_manifest(strict_json(metadata.decode('utf-8')) if pure else json.loads(metadata), slug, number)
            elif path in (f'{slug}/{name}' for name in PAGES):
                require(member.size <= 65536, 'oversized page')
                pages[path.split('/')[1]] = archive.extractfile(member).read()
    require(not expected, f'missing files: {sorted(expected)}')
    if pages:
        require(tool is not None, 'missing trusted page verifier')
        with tempfile.TemporaryDirectory() as tmp:
            for name in PAGES:
                (Path(tmp)/name).write_bytes(pages[name])
            command = [tool, 'verify', slug, number, tmp]
            if dev_root is not None:
                command.append(dev_root)
            subprocess.run(command, check=True, env={})
    return Release(metadata, pages, revision, worker)


def reusable_worker(slug):
    return PROFILES[slug]['market'] and 'lyricSearch' not in PROFILES[slug] and not page_only(slug)


def reuse_request(value, slug, number, mode):
    if value == '':
        return None, {}
    match = re.fullmatch(rf'({VERSION}):x86_64=([0-9a-f]{{64}}),aarch64=([0-9a-f]{{64}})', value)
    require(match and mode in ('check', 'publish') and reusable_worker(slug),
            'expected explicit playback market worker version and both SHA-256 pins')
    old, x86, arm = match.groups()
    require(x86 != arm, 'expected distinct architecture-specific worker pins')
    require(has_pages(slug, old) and version('v' + old) < version('v' + number)
            and max(version('v' + old)) < 100_000, 'expected an older native release')
    return old, {'x86_64': x86, 'aarch64': arm}


def strict_json(raw):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), 'duplicate JSON key')
        return obj

    def reject(_):
        raise ValueError('expected integer JSON numbers')

    return json.loads(raw, object_pairs_hook=unique, parse_float=reject, parse_constant=reject)


def contract(metadata):
    manifest = strict_json(metadata.decode('utf-8'))
    del manifest['version']  # Include even editor text and all nested version fields.
    return digest(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode())


def signed_digests(root, slug, old):
    raw = (root/'services-v2.json').read_bytes()
    require(0 < len(raw) <= 512 << 10, 'invalid service catalog size')
    envelope = strict_json(raw)
    require(set(envelope) == {'payload', 'signature'}, 'unexpected catalog envelope')
    verify_signature((root/'services.pub').read_text().strip(), envelope['payload'], envelope['signature'])
    catalog = strict_json(envelope['payload'])
    require(set(catalog) == {'format', 'revision', 'expires', 'items'} and catalog['format'] == 'yunn.services.v1'
            and type(catalog['revision']) is int and catalog['revision'] > 0
            and type(catalog['expires']) is int and catalog['expires'] > time.time(), 'invalid or expired catalog')
    service_id = 'tech.yunn.' + slug
    matches = [item for item in catalog['items'] if item['version'] == old and
               (item['id'] == service_id or item['slug'] == slug)]
    require(len(matches) == 1, 'missing or ambiguous signed release')
    item = matches[0]
    sums = item['digests']
    require(item == dict(id=service_id, slug=slug, name=PROFILES[slug]['name'], version=old, digests=sums)
            and set(sums) == set(MACHINES) and all(re.fullmatch('[0-9a-f]{64}', s) for s in sums.values()),
            'unexpected signed release identity or digests')
    return sums


def reuse_workers(slug, old, pins, temp):
    """Only run in the public resolve job, before any private checkout or signing."""
    require(reusable_worker(slug), 'expected a reusable playback worker')
    sums = signed_digests(Path(__file__).resolve().parents[2], slug, old)
    tag = f'{slug}-v{old}'
    releases = {}
    for arch in MACHINES:
        file = temp/f'{tag}-linux-{arch}.tar.gz'
        url = f'https://github.com/ca-x/yunn-plugins-releases/releases/download/{tag}/{file.name}'
        subprocess.run(['curl', '-q', '-fsSL', '--proto', '=https', '--proto-redir', '=https',
                        '--max-redirs', '3', '--max-time', '60',
                        '--max-filesize', str(4 << 20), '-o', file, url], env={}, check=True)
        data = verify(file, arch, None, slug, old, tool=temp/'native-pages', archive_sha=sums[arch])
        require(digest(data.worker) == pins[arch], 'old worker SHA-256 mismatch')
        releases[arch] = data
    require(releases['x86_64'] == releases['aarch64'], 'inconsistent old releases across architectures')
    expected = contract(releases['x86_64'].manifest)
    out = temp/'reused-workers'
    out.mkdir()
    for arch, data in releases.items():
        (out/arch).write_bytes(data.worker)
    return expected


def check_new_release(slug, number, tags):
    # The template isn't in services-v2.json. Published tags cover it as well.
    require(has_pages(slug, number), 'cannot publish another legacy worker')
    for tag in tags:
        if tag.startswith(slug + '-v'):
            require(version('v' + number) > version(tag.split('-', 1)[1]), 'service version must increase')


def main():
    env = os.environ
    tag, source, mode = env['TAG'], env['SOURCE'], env['MODE']
    slug, number, profile = resolve(tag, source, mode)
    pure = page_only(slug)
    request = env.get('REUSE_WORKER', '')
    old, pins = reuse_request(request, slug, number, mode)
    if sys.argv[1] == 'resolve':
        if mode == 'publish':
            if slug in NATIVE_FROM:
                tags = subprocess.check_output(['git', 'tag', '--list', slug + '-v*'], text=True)
                check_new_release(slug, number, tags.splitlines())
            if not (profile.get('native') and profile['market']):
                check_core(profile)
        slot = '' if pure or 'lyricSearch' in profile else '，授权槽 5001'
        notes = f"Core ≥ {profile['core']}{slot}。{profile['notes']}"
        if profile['market']:
            notes += '经独立签发后可从韵声插件市场安装。'
        if old:
            notes += f' 仅更新界面，复用 Worker（版本及 SHA-256）：{request}。'
        outputs = dict(slug=slug, version=number, notice=profile['notice'], notes=notes,
                       native=json.dumps(profile.get('native', False)), page_only=json.dumps(pure),
                       packer='' if pure else PACK_SHA256,
                       title=profile.get('title', profile['name']), market=json.dumps(profile['market']))
        for key, value in outputs.items():
            print(f'{key}={value}')
    elif sys.argv[1] == 'core-ready':
        require(mode == 'publish' and profile.get('native') and profile['market'], 'not a native catalog release')
        check_core(profile)
    elif sys.argv[1] == 'reuse':
        require(old, 'missing explicit worker pins')
        print('contract=' + reuse_workers(slug, old, pins, Path(env['RUNNER_TEMP'])))
    elif sys.argv[1] == 'page-data':
        require(pure and mode != 'renew' and len(sys.argv) == 3, 'unexpected page-only staging')
        data = page_data(Path(sys.argv[2])/slug, slug, number)
        out = Path(env['RUNNER_TEMP'])/'page-data'
        out.mkdir()
        for name, payload in data.items():
            (out/name).write_bytes(payload)
    elif sys.argv[1] in ('worker', 'assemble', 'verify'):
        worker_only = sys.argv[1] == 'worker'
        assemble = sys.argv[1] == 'assemble'
        require(not worker_only or (not pure and len(sys.argv) == 3 and mode != 'renew'), 'unsupported worker build')
        require(not assemble or mode != 'renew', 'renewal must use original release bytes')
        first = None
        published = {}
        require(not (assemble or pure) or len(sys.argv) == 2, 'expected both architectures together')
        # Keep the usual pair of release filenames, but never fork a UI-only release by CPU.
        common = page_archive(Path(env['RUNNER_TEMP']), slug, number, source) if assemble and pure else None
        for arch in sys.argv[2:] or MACHINES:
            require(arch in MACHINES, 'unsupported architecture')
            file = Path(env['RELEASE_DIR'])/f'{tag}-linux-{arch}.tar.gz'
            tool = dev_root = None
            if profile.get('native') and not worker_only:
                tool = Path(env['RUNNER_TEMP'])/'page-tool/native-pages'
                pages = Path(env['RUNNER_TEMP'])/'pages'
                if assemble and pure:
                    with file.open('xb') as stream:
                        stream.write(common)
                elif assemble:
                    attach(file, slug, pages)
                if mode == 'check':
                    dev_root = pages/'pages.pub'
            data = verify(file, arch, source, slug, number, tool=tool, dev_root=dev_root, worker_only=worker_only)
            if pure:
                payload = file.read_bytes()
                require(common is None or payload == common, 'page-only archives differ between architectures')
                common = payload
            if old:
                require(digest(data.worker) == pins[arch], 'reused worker SHA-256 mismatch')
                require(contract(data.manifest) == env.get('REUSE_CONTRACT'), 'worker manifest contract changed')
            require(first is None or first == data, 'manifest or native pages differ between architectures')
            first = data
            if sys.argv[1] == 'verify' and mode == 'publish' and profile.get('native') and reusable_worker(slug):
                published[arch] = digest(data.worker)
        if published.keys() == MACHINES.keys():
            print(f"{tag} reuse_worker={number}:x86_64={published['x86_64']},aarch64={published['aarch64']}")
    else:
        raise ValueError('unknown command')


if __name__ == '__main__':
    main()
