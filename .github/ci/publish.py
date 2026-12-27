"""Commit the verified market atomically, then finish its four-asset release."""
import json
import os
from pathlib import Path
import shutil
import subprocess

from market import BASE, digest, require, version


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def commit(out, state):
    tag = state['tag']
    previous = json.loads(Path('market.json').read_bytes())
    require(digest(Path('catalog.json').read_bytes()) == previous['sha256'], 'unexpected live catalog')
    if tag == previous['tag']:
        require(state == previous, 'source tag or signed bytes changed during recovery')
        require(run('git', 'show', f'{tag}:market.json') == Path('market.json').read_text().strip(),
                'market tag and main differ')
        return
    require(version(tag) > version(previous['tag']) >= version(BASE)
            and state['revision'] > previous['revision'], 'non-increasing release')
    # Keep previously published versioned files for old clients and rollback checks.
    shutil.copytree(out/'packages', 'packages', dirs_exist_ok=True)
    for file in ('catalog.json', 'market.json', 'SHA256SUMS'):
        shutil.copyfile(out/file, file)
    run('git', 'add', '--', 'catalog.json', 'market.json', 'SHA256SUMS', 'packages')
    run('git', '-c', 'user.name=github-actions[bot]', '-c',
        'user.email=41898282+github-actions[bot]@users.noreply.github.com',
        'commit', '-m', f"Publish {tag} from {state['source']}")
    run('git', 'tag', tag)
    # Core reads main/catalog.json. No force-push; the tag and main must advance together.
    run('git', 'push', '--atomic', 'origin', 'HEAD:main', 'refs/tags/'+tag)


def release(out, state):
    tag = state['tag']
    title = f'韵声插件市场 {tag}'
    notes = (f"目录修订 {state['revision']}。请独立核对公钥，验签后逐项批准。\n\n"
             f"Source: {state['source']}\nCatalog SHA-256: {state['sha256']}")
    assets = ['catalog.json', 'catalog.pub', 'SHA256SUMS', f'yunn-ui-plugins-{tag[1:]}.zip']
    expected = {name: 'sha256:'+digest((out/name).read_bytes()) for name in assets}
    if tag not in run('gh', 'release', 'list', '--limit', '100', '--json', 'tagName',
                      '--jq', '.[].tagName').splitlines():
        run('gh', 'release', 'create', tag, '--draft', '--verify-tag', '--title', title, '--notes', notes)

    def inspect():
        data = json.loads(run('gh', 'release', 'view', tag, '--json', 'assets,isDraft,body'))
        require(data['isDraft'] and data['body'].replace('\r\n', '\n').strip() == notes, 'unexpected release or source')
        actual = {a['name']: a['digest'] for a in data['assets']}
        require(actual.items() <= expected.items(), 'unexpected or damaged draft asset')
        return actual

    present = inspect()
    missing = [str(out/a) for a in assets if a not in present]
    if missing:
        run('gh', 'release', 'upload', tag, *missing)
    require(inspect() == expected, 'incomplete draft')
    run('gh', 'release', 'edit', tag, '--draft=false', '--latest')


if __name__ == '__main__':
    output = Path(os.environ['RUNNER_TEMP'])/'market'
    market = json.loads((output/'market.json').read_bytes())
    commit(output, market)
    release(output, market)
