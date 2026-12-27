"""Build the public v1 catalog. Never copy the private workspace to the market."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = '331f3b7f93b780bfe121fdb6ab70ce871855a143c37370c88267ae39bca6fc1b'
PUBLISHER = 'd207e5cf509114d811b3999288fc26ed8d6aecd21e43435e84e88e7cca10c533'
BASE = 'v1.0.0'
FIRST_SOURCE = '551aea2a977825e7b120038f537d417fbe4e610c'
VERSION = r'(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def version(tag):
    require(len(tag) <= 33 and re.fullmatch('v' + VERSION, tag), 'expected vX.Y.Z')
    return tuple(map(int, tag[1:].split('.')))


def select(lines, latest, tag, pin, publish, live=None):
    tags = {}
    for line in lines:
        sha, ref = line.split()
        match = re.fullmatch(r'refs/tags/(v' + VERSION + r')(\^\{\})?', ref)
        if match and len(match[1]) <= 33 and re.fullmatch('[a-f0-9]{40}', sha):
            if match[2] or match[1] not in tags:  # prefer the peeled commit
                tags[match[1]] = sha
    floor = version(latest)
    require(floor >= version(BASE), 'invalid latest release')
    if publish and live and latest != live['tag']:
        # main is the commit point. Finish its exact draft before advancing again.
        require(version(live['tag']) > floor and (not tag or tag == live['tag'])
                and (not pin or pin == live['source']), 'unfinished or inconsistent release')
        tag, pin = live['tag'], live['source']
    if not tag:
        tag = min((t for t in tags if version(t) > floor), key=version, default=None)
        if not tag:
            return None
    require(tag in tags and (not pin or pin == tags[tag]), 'unknown or moved source tag')
    if tag == BASE:
        require(tags[tag] == FIRST_SOURCE, 'historical source moved')
    if publish:
        require(version(tag) > floor, 'cannot publish over an existing release')
    return tag, tags[tag]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def verify(key, text, signature):
    require(re.fullmatch('[a-f0-9]{128}', signature), 'invalid signature format')
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d/'pub').write_bytes(bytes.fromhex('302a300506032b6570032100' + key))
        (d/'message').write_bytes(text.encode())
        (d/'sig').write_bytes(bytes.fromhex(signature))
        result = subprocess.run(['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin',
                                 '-keyform', 'DER', '-inkey', 'pub', '-sigfile', 'sig',
                                 '-in', 'message'], cwd=d, capture_output=True)
        require(result.returncode == 0, 'signature verification failed')


def verify_catalog(raw, built=None):
    require(len(raw) <= 1048576, 'oversize catalog')
    envelope = json.loads(raw)
    text, signature = envelope['catalog'], envelope['signature']
    verify(ROOT, text, signature)
    require(raw == (compact(dict(catalog=text, signature=signature)) + '\n').encode(),
            'unexpected envelope data')
    catalog = json.loads(text)
    items = catalog['items']
    require(catalog['api'] == 1 and 0 < len(items) <= 64, 'unsupported catalog')
    require(type(catalog['revision']) is int and 0 < catalog['revision'] < 2**53 and
            type(catalog['expires']) is int and 0 < catalog['expires'] <= 253402300799,
            'invalid revision or expiry')
    if built is not None:
        # Match every manifest byte, including order, to the clean source build.
        specs = [pair[kind] for pair in built for kind in ('theme', 'layout')]
        require([compact(s) for s in specs] == [i['manifest'] for i in items],
                'signed catalog does not match the build')
    seen = set()
    for item in items:
        name, kind = item['id'], item['kind']
        require(re.fullmatch(r'tech\.yunn\.[a-z][a-z0-9-]*\.(theme|layout)', name)
                and name not in seen and name.split('.')[-1] == kind and len(name) <= 128,
                'invalid or duplicate plugin')
        seen.add(name)
        version('v' + item['version'])
        manifest = item['manifest']
        spec = json.loads(manifest)
        require(item['publisher'] == 'tech.yunn' and item['key'] == PUBLISHER
                and item['revoked'] is False and item['license'] == {'mode': 'included'}
                and spec['api'] == 1 and set(spec) == {'api', 'publisher', 'version', 'id', 'kind', kind}
                and all(item[k] == spec[k] for k in ('id', 'publisher', 'version', 'kind'))
                and digest(manifest.encode()) == item['sha256'], 'manifest mismatch')
        verify(PUBLISHER, manifest, item['signature'])
    return catalog


def package(raw, tag, source, current, out, now):
    version(tag)
    require(re.fullmatch('[0-9a-f]{40}', source), 'invalid source revision')
    require((current/'catalog.pub').read_text() == ROOT+'\n', 'unexpected root key')
    old = (current/'catalog.json').read_bytes()
    previous, catalog = verify_catalog(old), verify_catalog(raw)
    require(catalog['expires'] > now, 'expired catalog')
    require(raw == old or catalog['revision'] > previous['revision'], 'revision rollback or reuse')
    files = {'catalog.pub': (ROOT+'\n').encode(), 'catalog.json': raw}
    for item in catalog['items']:
        name, number = item['id'], item['version']
        folder = f'packages/{name}/{number}'
        history = current/'packages'/name
        for prior in history.glob('*/manifest.json'):
            require(version('v'+number) >= version('v'+prior.parent.name), 'plugin downgrade')
            if prior.parent.name == number:
                require(digest(prior.read_bytes()) == item['sha256'], 'changed published version')
        files[folder+'/manifest.json'] = item['manifest'].encode()
        files[folder+'/manifest.sig'] = bytes.fromhex(item['signature'])
    files['SHA256SUMS'] = ''.join(f'{digest(files[p])}  {p}\n' for p in sorted(files)).encode()
    for name, data in files.items():
        path = out/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    with zipfile.ZipFile(out/f'yunn-ui-plugins-{tag[1:]}.zip', 'w') as archive:
        for path in sorted(files):
            archive.writestr(zipfile.ZipInfo(path), files[path])
    state = dict(tag=tag, source=source, revision=catalog['revision'], sha256=digest(raw))
    (out/'market.json').write_text(json.dumps(state, indent=2)+'\n')
    return state


def main():
    cmd = sys.argv[1]
    env = os.environ
    if cmd == 'select':
        chosen = select((Path(env['RUNNER_TEMP'])/'tags').read_text().splitlines(),
                        env['LATEST'], env.get('TAG'), env.get('PIN'), env['MODE'] == 'publish',
                        json.loads(Path('market.json').read_bytes()))
        if chosen:
            with open(env['GITHUB_OUTPUT'], 'a') as out:
                print(f'tag={chosen[0]}\nsource={chosen[1]}', file=out)
        return
    tag, source = env['TAG'], env['SOURCE']
    version(tag)
    if cmd == 'build':
        src = Path('private')
        proof = Path('baseline.json') if tag == BASE else src/'market'/f'{tag}.json'
        raw = proof.read_bytes()
        verify_catalog(raw, json.loads((src/'dist/builtin.json').read_bytes()))
        # The job output is passed via a single Linux environment variable.
        require(len(raw) <= 96_000, 'catalog exceeds CI job transfer limit')
        # Only verified, already public-format data crosses the job boundary.
        with open(env['GITHUB_OUTPUT'], 'a') as out:
            print('catalog='+base64.b64encode(raw).decode(), file=out)
    else:
        require(cmd == 'package', 'unknown command')
        raw = base64.b64decode(env['CATALOG'], validate=True)
        out = Path(env['RUNNER_TEMP'])/'market'
        state = package(raw, tag, source, Path('.'), out, time.time())
        if tag == BASE:
            require((out/'SHA256SUMS').read_bytes() == Path('baseline.sums').read_bytes(),
                    'historical checksum mismatch')
        print(state)


if __name__ == '__main__':
    main()
