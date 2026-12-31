// Exercise only the reviewed packer: no worker, plugin imports or CI signing key.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash, generateKeyPairSync, verify } from 'node:crypto';
import { existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [, , services, slug, pages] = process.argv;
const profiles = JSON.parse(readFileSync(new URL('../ci/service-profiles.json', import.meta.url)));
const modes = { lx: [], netease: ['--netease'], mygo: ['--mygo'], radio: ['--radio'], lyrics: ['--lyrics'],
  musicnest: ['--musicnest', 'library.example.org'] };
assert(Object.hasOwn(modes, slug));
const mode = modes[slug];
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const file = join(services, 'pack.mjs');
assert(lstatSync(file).isFile() && lstatSync(file).size <= 1 << 20);
const pack = readFileSync(file);
assert.equal(sha(pack), process.env.PACK_SHA256, 'unreviewed pack.mjs');
const manifest = JSON.parse(readFileSync(join(services, slug, 'manifest.json')));
assert.equal(manifest.id, `tech.yunn.${slug}`);
if (slug === 'lyrics') {
  assert.deepEqual(manifest.lyricSearch, profiles.lyrics.lyricSearch);
  assert.deepEqual(manifest.request, ['ui']);
  assert.deepEqual(manifest.settings, []);
  assert.deepEqual(Object.keys(manifest).sort(), ['id', 'lyricSearch', 'name', 'protocol', 'request', 'settings', 'version']);
}
const files = ['desktop.nshpkg', 'android.nshpkg'];
const bytes = files.map(name => readFileSync(join(pages, name)));
const root = mkdtempSync(join(tmpdir(), 'operator-test-'));
try {
  const staging = join(root, 'staging');
  mkdirSync(join(staging, slug), {recursive:true});
  writeFileSync(join(staging, 'pack.mjs'), pack);
  writeFileSync(join(staging, slug, 'manifest.json'), JSON.stringify(manifest));
  writeFileSync(join(staging, slug, profiles[slug].notice), 'test notice');
  const {privateKey, publicKey} = generateKeyPairSync('ed25519');
  const pem = join(root, 'disposable.pem');
  writeFileSync(pem, privateKey.export({format:'pem', type:'pkcs8'}), {mode:0o600});
  const worker = join(root, 'not-an-executable');
  writeFileSync(worker, 'test worker');
  const run = (out, ...args) => execFileSync(process.execPath,
    [join(staging, 'pack.mjs'), worker, pem, join(root, out), ...mode, ...args],
    {env:{}, stdio:'pipe', encoding:'utf8'});
  const host = 'library.example.org';
  if (slug === 'musicnest') {
    manifest.settings[0].options = [host];
    manifest.browse.hosts = [host];
  }
  manifest.sha256 = sha(readFileSync(worker));
  // Only a signed market archive may supply the lyric picker to Core.
  for (const native of slug === 'lyrics' ? [false] : [false, true]) {
    const out = native ? 'native' : 'legacy';
    const printed = run(out, ...(native ? ['--native', pages] : []));
    assert.equal(printed.trim(), Buffer.from(publicKey.export({format:'jwk'}).x,'base64url').toString('hex'));
    const dir = join(root, out, manifest.id);
    const data = readFileSync(join(dir, 'manifest.json'));
    assert(verify(null, data, publicKey, readFileSync(join(dir, 'manifest.sig'))));
    assert.deepEqual(JSON.parse(data), native ? {...manifest, native:bytes.map(sha)} : manifest);
    for (const [i, name] of files.entries()) {
      const target = join(dir, name);
      if (native) assert.deepEqual(readFileSync(target), bytes[i]);
      else assert(!existsSync(target));
    }
  }
  if (slug === 'netease' || slug === 'musicnest') {
    run('compatible', '--no-lyrics', '--native', pages);
    const saved = JSON.parse(readFileSync(join(root, 'compatible', manifest.id, 'manifest.json')));
    assert.deepEqual(saved.native, bytes.map(sha));
    assert(!Object.hasOwn(saved.browse, 'lyrics'));
  }
  const bad = join(root, 'bad');
  mkdirSync(bad);
  const desktop = join(bad, files[0]);
  const android = join(bad, files[1]);
  const reject = (...args) => {
    assert.throws(() => run('rejected', ...args));
    assert(!existsSync(join(root, 'rejected')));
  };
  reject('--native');
  if (slug === 'lyrics') reject('--native', pages);
  reject('--native', pages, '--native', pages);
  writeFileSync(desktop, bytes[0]);
  reject('--native', bad); // missing Android
  symlinkSync(join(pages, files[1]), android);
  reject('--native', bad);
  rmSync(android);
  for (const value of [bytes[0], bytes[1].subarray(0, 76), Buffer.alloc(65537)]) {
    writeFileSync(android, value);
    reject('--native', bad);
  }
  if (slug === 'radio' || slug === 'lyrics') {
    reject(host);
    reject('--no-lyrics', '--native', pages);
  }
} finally {
  rmSync(root, {recursive:true, force:true});
}
