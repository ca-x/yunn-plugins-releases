// Only a verified release's public metadata enters the market. No preset keys,
// decryption or executable service offers are involved.
import assert from 'node:assert/strict';
import {createHash, createPrivateKey, createPublicKey, sign, verify} from 'node:crypto';
import {appendFileSync, existsSync, readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const format = 'yunn.effects.market.v1';
const id = 'yunn.effects';
const filename = `${id}.yne`;
const file = 'effects-v1.json';
const publicKey = hex => createPublicKey({key:{kty:'OKP',crv:'Ed25519',x:Buffer.from(hex,'hex').toString('base64url')},format:'jwk'});

function versionParts(version) {
  if (typeof version !== 'string' || !/^(0|[1-9]\d{0,9})\.(0|[1-9]\d{0,9})\.(0|[1-9]\d{0,9})$/.test(version)) return;
  const parts = version.split('.').map(Number);
  if (parts.every(n => n <= 0xffffffff)) return parts;
}

export function latest(releases) {
  const candidates = [];
  for (const entry of releases) {
    if (entry.draft !== false || entry.prerelease !== false || !entry.tag_name.startsWith('effects-v')) continue;
    const version = versionParts(entry.tag_name.slice('effects-v'.length));
    if (version) candidates.push({...entry, version});
  }
  candidates.sort(({version:a}, {version:b}) => b[0]-a[0] || b[1]-a[1] || b[2]-a[2]);
  const pick = candidates[0];
  assert(pick && pick.tag_name !== candidates[1]?.tag_name, 'missing or ambiguous stable effects release');
  // Never silently downgrade to an older package when the newest one is incomplete.
  const asset = (name, limit) => {
    const found = pick.assets.filter(a => a.name === name);
    assert.equal(found.length, 1, `expected a single ${name}`);
    const [a] = found;
    assert(a.state === 'uploaded' && a.size > 0 && a.size <= limit);
    return a;
  };
  asset('SHA256SUMS', 1024);
  const {digest} = asset(filename, 96*1024);
  assert.match(digest, /^sha256:[0-9a-f]{64}$/);
  return {tag:pick.tag_name, sha256:digest.slice(7)};
}

export function release(bytes, tag, digest, publisher) {
  assert(bytes.length && bytes.length <= 96*1024);
  assert.equal(createHash('sha256').update(bytes).digest('hex'), digest);
  const env = JSON.parse(bytes);
  assert.deepEqual(Object.keys(env).sort(), ['ciphertext','header','keyBox','nonce','signature']);
  const decode = field => {
    const value = Buffer.from(env[field], 'base64');
    assert.equal(value.toString('base64').replace(/=+$/, ''), env[field]);
    return value;
  };
  const header = decode('header'), nonce = decode('nonce'), data = decode('ciphertext');
  assert(header.length <= 1024 && nonce.length === 12 && data.length > 16 && data.length <= 65552);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(header.length);
  const keyBox = decode('keyBox');
  assert.equal(keyBox.length, 148);
  assert(keyBox.some(b => b !== 0));
  const body = Buffer.concat([Buffer.from('yunn.effects.v2\0'), length, header, nonce, data]);
  const hash = createHash('sha256').update(body).digest();
  const signed = Buffer.concat([Buffer.from('yunn.effects.grant.v2\0'), hash, keyBox]);
  assert(verify(null, signed, publisher, decode('signature')), 'invalid publisher signature');
  const {version,revision} = JSON.parse(header);
  assert.deepEqual(JSON.parse(header), {schema:2,id,version,revision,engine:1,kid:'yunn-publisher-1'});
  assert(versionParts(version));
  assert.equal(tag, `effects-v${version}`);
  assert(Number.isSafeInteger(revision) && revision > 0);
  return {format,id,version,revision,sha256:digest};
}

export function update(item, previous, mode, expires) {
  assert(['publish','renew'].includes(mode));
  assert(Number.isSafeInteger(expires) && expires > Date.now()/1000);
  if (previous) {
    const {expires:oldExpiry, ...old} = previous;
    assert.equal(old.format,format);
    if (mode === 'renew' || old.revision === item.revision) {
      assert.deepEqual(item, old);
      if (mode !== 'renew' || expires <= oldExpiry) return previous;
    } else {
      assert(item.revision > old.revision && item.version !== old.version);
      const a = item.version.split('.').map(BigInt), b = old.version.split('.').map(BigInt);
      const i = a.findIndex((v,j) => v !== b[j]);
      assert(i >= 0 && a[i] > b[i]);
    }
    expires = Math.max(expires, oldExpiry);
  } else assert.equal(mode, 'publish');
  return {...item,expires};
}

// A repeated run is a no-op except during the last 30 days of validity.
export function reconcile(item, previous, issued) {
  const renew = previous?.revision === item.revision && previous.expires <= issued + 30*86400;
  return update(item, previous, renew ? 'renew' : 'publish', issued + 366*86400);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (process.argv[2] === '--select') {
    const {tag,sha256} = latest(JSON.parse(readFileSync(0,'utf8')));
    console.log(`TAG=${tag}\nEXPECTED_SHA256=${sha256}`);
    process.exit(0);
  }
  const {TAG, EXPECTED_SHA256, RELEASE_DIR, ISSUED} = process.env;
  const publisher = publicKey(readFileSync('publisher.pub','utf8').trim());
  const bytes = readFileSync(join(RELEASE_DIR, filename));
  const item = release(bytes, TAG, EXPECTED_SHA256, publisher);
  assert.equal(readFileSync(join(RELEASE_DIR,'SHA256SUMS'),'utf8').trim(), `${item.sha256}  ${filename}`);
  const catalogKey = publicKey(readFileSync('services.pub','utf8').trim());
  let previous;
  if (existsSync(file)) {
    const {payload,signature} = JSON.parse(readFileSync(file));
    assert(verify(null,Buffer.from(payload),catalogKey,Buffer.from(signature,'hex')));
    previous = JSON.parse(payload);
  }
  const next = reconcile(item, previous, Date.parse(ISSUED)/1000);
  if (process.env.GITHUB_OUTPUT) appendFileSync(process.env.GITHUB_OUTPUT, `changed=${next !== previous}\n`);
  if (next !== previous && process.argv[2] === '--sign') {
    const payload = JSON.stringify(next);
    const key = createPrivateKey(process.env.SERVICES_SIGNING_KEY);
    assert(createPublicKey(key).equals(catalogKey));
    const signature = sign(null,Buffer.from(payload),key);
    assert(verify(null,Buffer.from(payload),catalogKey,signature));
    writeFileSync(file,JSON.stringify({payload,signature:signature.toString('hex')})+'\n');
  }
  console.log(`Verified ${TAG} · revision ${item.revision} · SHA-256 ${item.sha256}`);
}
