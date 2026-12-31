// The subprocess sees only a synthetic catalog, inert assets and a disposable test key.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash, generateKeyPairSync, sign, verify } from 'node:crypto';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const signer = fileURLToPath(new URL('./catalog.mjs', import.meta.url));
const sha = data => createHash('sha256').update(data).digest('hex');
const netease = 'netease-v0.1.0';

function fixture(t) {
  const cwd = mkdtempSync(join(tmpdir(), 'yunn-catalog-test-'));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const file = join(cwd, 'services-v2.json');
  const issued = Math.floor(Date.now() / 1000);
  const payload = JSON.stringify({
    format: 'yunn.services.v1', revision: 1, expires: issued + 3600,
    items: [{ id: 'tech.yunn.lx', slug: 'lx', name: '洛雪 · LX', version: '1.2.2',
      digests: { x86_64: sha('x86'), aarch64: sha('arm') } }]
  });
  writeFileSync(join(cwd, 'services.pub'), Buffer.from(publicKey.export({format:'jwk'}).x, 'base64url').toString('hex'));
  writeFileSync(file, JSON.stringify({payload, signature: sign(null, Buffer.from(payload), privateKey).toString('hex')}));

  function read() {
    const envelope = JSON.parse(readFileSync(file));
    assert.deepEqual(Object.keys(envelope).sort(), ['payload', 'signature']);
    assert(verify(null, Buffer.from(envelope.payload), publicKey, Buffer.from(envelope.signature, 'hex')));
    return JSON.parse(envelope.payload);
  }

  function run(tag, mode = 'publish', { bytes = 'test', delay = 0, fail, digest, identical = false } = {}) {
    const before = readFileSync(file);
    const sums = ['aarch64', 'x86_64'].map(arch => {
      const name = `${tag}-linux-${arch}.tar.gz`;
      const contents = identical ? bytes : bytes + arch;
      writeFileSync(join(cwd, name), contents);
      return `${sha(contents)}  ${name}\n`;
    }).join('');
    writeFileSync(join(cwd, 'SHA256SUMS'), sums);
    const result = spawnSync(process.execPath, [signer], {cwd, encoding: 'utf8', env: {
      TAG: tag, MODE: mode, RELEASE_DIR: cwd, EXPECTED_SUMS: digest ?? sha(sums),
      ISSUED: new Date((issued + delay) * 1000).toISOString(),
      SERVICES_SIGNING_KEY: privateKey.export({format:'pem', type:'pkcs8'})
    }});
    if (fail) {
      assert.notEqual(result.status, 0);
      assert.match(result.stderr, fail);
      assert.deepEqual(readFileSync(file), before);
    } else {
      assert.equal(result.status, 0, result.stderr);
    }
    return read();
  }
  return {read, run};
}

test('NetEase 0.1.0 appends a legacy-compatible offer without changing LX or MyGo', t => {
  const {run} = fixture(t);
  const previous = run('mygo-v0.1.1');
  const next = run(netease);
  assert.deepEqual(Object.keys(next).sort(), ['expires', 'format', 'items', 'revision']);
  assert.equal(next.format, 'yunn.services.v1');
  assert.equal(next.revision, previous.revision + 1);
  assert.deepEqual(next.items.slice(0, -1), previous.items);
  assert.deepEqual(next.items.at(-1), {
    id: 'tech.yunn.netease', name: '网易云音乐 / NetEase Cloud Music', slug: 'netease', version: '0.1.0',
    digests: { aarch64: sha('testaarch64'), x86_64: sha('testx86_64') }
  });
  assert.deepEqual(run(netease), next);
  assert.equal(run('lx-v1.2.3').items.at(-1).name, '洛雪 · LX');
});

test('radio appends independently and cannot replace either architecture on retry or renewal', t => {
  const {run} = fixture(t);
  const previous = run('netease-v0.1.4');
  const tag = 'radio-v0.1.0';
  run(tag, 'renew', {fail: /AssertionError/});
  run(tag, 'publish', {digest: sha('wrong'), fail: /AssertionError/});
  const next = run(tag);
  assert.equal(next.revision, previous.revision + 1);
  assert.deepEqual(next.items.slice(0, -1), previous.items);
  assert.deepEqual(next.items.at(-1), {
    id: 'tech.yunn.radio', name: '世界电台 / Radio Browser', slug: 'radio', version: '0.1.0',
    digests: { aarch64: sha('testaarch64'), x86_64: sha('testx86_64') }
  });
  assert.deepEqual(run(tag), next);
  run(tag, 'publish', {bytes: 'changed', fail: /AssertionError/});
  run(tag, 'renew', {bytes: 'changed', fail: /AssertionError/});
  run('radio-v0.0.9', 'publish', {fail: /version must increase/});
  assert.deepEqual(run(tag, 'renew', {delay: 60}).items, next.items);
});

test('lyrics keeps the legacy offer shape and is independent of NetEase playback', t => {
  const {run} = fixture(t);
  const previous = run('netease-v0.1.1');
  const tag = 'lyrics-v0.1.0';
  const next = run(tag);
  assert.deepEqual(next.items.slice(0, -1), previous.items);
  assert.deepEqual(next.items.at(-1), {
    id: 'tech.yunn.lyrics', name: '附加歌词源 / Additional lyric sources', slug: 'lyrics', version: '0.1.0',
    digests: { aarch64: sha('testaarch64'), x86_64: sha('testx86_64') }
  });
  assert.deepEqual(run(tag, 'renew', {delay: 60}).items, next.items);
  const native = run('lyrics-v0.1.1', 'publish', {bytes: 'pair'});
  assert.deepEqual(native.items.slice(0, -1), next.items);
  assert.deepEqual(native.items.at(-1), {
    ...next.items.at(-1), version: '0.1.1',
    digests: { aarch64: sha('pairaarch64'), x86_64: sha('pairx86_64') }
  });
  assert.deepEqual(run('lyrics-v0.1.1', 'renew', {bytes: 'pair', delay: 120}).items, native.items);
  run(tag, 'renew', {fail: /AssertionError/});
});

for (const [slug, name] of [['lyricstyles', '歌词效果 / Lyric styles'], ['players', '播放器主题 / Player themes']]) {
  test(`${slug} appends and renews independently with a single archive under both names`, t => {
    const {run, read} = fixture(t);
    const previous = read(); // Neither playback updates nor another page-only release are prerequisites.
    const tag = `${slug}-v0.1.0`;
    const pair = {identical: true, bytes: slug};
    for (const invalid of ['0.0.9', '1.2.100000']) {
      run(`${slug}-v${invalid}`, 'publish', {...pair, fail: new RegExp(`Invalid ${slug} version`)});
    }
    run(tag, 'publish', {fail: /Page-only archives must be identical/});
    run(tag, 'renew', {...pair, fail: /AssertionError/});
    const next = run(tag, 'publish', pair);
    assert.deepEqual(next.items.slice(0, -1), previous.items);
    assert.deepEqual(next.items.at(-1), {
      id: `tech.yunn.${slug}`, name, slug, version: '0.1.0',
      digests: {aarch64: sha(pair.bytes), x86_64: sha(pair.bytes)}
    });
    assert.deepEqual(run(tag, 'publish', pair), next);
    for (const mode of ['publish', 'renew']) {
      run(tag, mode, {...pair, bytes: 'different', fail: /AssertionError/});
    }
    const other = slug === 'players' ? 'lyricstyles' : 'players';
    const both = run(`${other}-v0.1.0`, 'publish', {...pair, bytes: other});
    assert.deepEqual(both.items.slice(0, -1), next.items);
    const lyrics = run('lyrics-v0.1.1');
    assert.deepEqual(run(tag, 'renew', {...pair, delay: 60}).items, lyrics.items);
    run(`${slug}-v0.1.1`, 'publish', {...pair, bytes: 'next'});
    run(tag, 'renew', {...pair, fail: /AssertionError/});
  });
}

test('renew is idempotent, per service and pinned to both original digests', t => {
  const {run} = fixture(t);
  const published = run(netease);
  const renewed = run(netease, 'renew', {delay: 60});
  assert.deepEqual(renewed.items, published.items);
  assert.equal(renewed.expires, published.expires + 60);
  assert.equal(renewed.revision, published.revision + 1);
  assert.deepEqual(run(netease, 'renew', {delay: 60}), renewed);
  run(netease, 'renew', {bytes: 'changed', fail: /AssertionError/});
  run(netease, 'publish', {bytes: 'changed', fail: /AssertionError/});
  run('netease-v0.0.9', 'publish', {fail: /version must increase/});
  run('netease-v0.1.1', 'publish', {digest: sha('wrong'), fail: /AssertionError/});
  run('netease-v0.1.1');
  run(netease, 'renew', {fail: /AssertionError/});
});

test('signer rejects MusicNest templates, unknown services and noncanonical versions', t => {
  const {run} = fixture(t);
  for (const mode of ['publish', 'renew']) {
    run('musicnest-v0.1.0', mode, {fail: /Not a market service tag/});
    run('other-v1.0.0', mode, {fail: /Not a market service tag/});
  }
  for (const tag of ['netease-v0.01.0', 'netease-v4294967296.0.0']) {
    run(tag, 'publish', {fail: /AssertionError/});
  }
});
