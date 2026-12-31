// Only data from the release crosses the signing boundary. Never load package code.
import assert from 'node:assert/strict';
import { createHash, createPrivateKey, createPublicKey, sign, verify } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const { TAG, MODE, RELEASE_DIR, EXPECTED_SUMS, ISSUED } = process.env;
assert(['publish', 'renew'].includes(MODE));
const profiles = JSON.parse(readFileSync(new URL('../ci/service-profiles.json', import.meta.url)));
const tag = /^([a-z]+)-v(\d+\.\d+\.\d+)$/.exec(TAG);
assert(tag && profiles[tag[1]]?.market === true, 'Not a market service tag');
const [, slug, version] = tag;
const id = `tech.yunn.${slug}`;
const { name } = profiles[slug];
const parts = version.split('.').map(Number);
assert(parts.join('.') === version && parts.every(n => n <= 0xffffffff));
const pageOnly = 'lyricStyles' in profiles[slug] || 'playerThemes' in profiles[slug];
if (pageOnly) {
  assert((parts[0] > 0 || parts[1] > 0) && parts.every(n => n < 100000), `Invalid ${slug} version`);
}
const file = 'services-v2.json';
const envelope = JSON.parse(readFileSync(file));
const key = createPrivateKey(process.env.SERVICES_SIGNING_KEY);
const pub = createPublicKey(key);
assert.equal(key.asymmetricKeyType, 'ed25519');
assert.equal(Buffer.from(pub.export({format:'jwk'}).x,'base64url').toString('hex'), readFileSync('services.pub','utf8').trim());
assert(verify(null, Buffer.from(envelope.payload), pub, Buffer.from(envelope.signature,'hex')));
const catalog = JSON.parse(envelope.payload);
assert.equal(catalog.format, 'yunn.services.v1');
const last = catalog.items.findLast(item => item.id === id);
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const sums = readFileSync(join(RELEASE_DIR, 'SHA256SUMS'));
if (MODE === 'publish') assert.equal(sha(sums), EXPECTED_SUMS);
const digests = {};
const lines = sums.toString().trim().split('\n');
assert.equal(lines.length, 2);
for (const arch of ['aarch64', 'x86_64']) {
  const filename = `${TAG}-linux-${arch}.tar.gz`;
  const bytes = readFileSync(join(RELEASE_DIR, filename));
  assert(bytes.length > 0 && bytes.length <= 4194304);
  digests[arch] = sha(bytes);
  assert(lines.includes(`${digests[arch]}  ${filename}`));
}
if (pageOnly) assert.equal(digests.aarch64, digests.x86_64, 'Page-only archives must be identical');
const item = {id, name, slug, version, digests};
if (MODE === 'renew' || version === last?.version) {
  assert.deepEqual(item, last);
  if (MODE === 'publish') process.exit(0); // retry after a successful push
} else {
  if (last) {
    const old = last.version.split('.').map(Number);
    const i = parts.findIndex((n,i) => n !== old[i]);
    assert(i >= 0 && parts[i] > old[i], `${name} version must increase`);
  }
  catalog.items.push(item);
}
// Stable across retries of the same run. Never shorten a valid catalog.
const expiry = Date.parse(ISSUED) / 1000 + 366 * 86400;
assert(Number.isSafeInteger(expiry) && expiry > Date.now()/1000);
if (MODE === 'renew' && expiry <= catalog.expires) process.exit(0);
catalog.expires = Math.max(catalog.expires, expiry);
assert(Number.isSafeInteger(++catalog.revision));
// Core 0.3.45–0.3.51 reject the entire catalog on any unknown field.
// Never spread the release profile (Core requirement, lyrics, etc.) into an offer.
assert.deepEqual(Object.keys(catalog).sort(), ['expires', 'format', 'items', 'revision']);
for (const offer of catalog.items) {
  assert.deepEqual(Object.keys(offer).sort(), ['digests', 'id', 'name', 'slug', 'version']);
  assert.deepEqual(Object.keys(offer.digests).sort(), ['aarch64', 'x86_64']);
}
const payload = JSON.stringify(catalog);
const signature = sign(null, Buffer.from(payload), key);
assert(verify(null, Buffer.from(payload), pub, signature));
const next = JSON.stringify({payload, signature:signature.toString('hex')})+'\n';
assert(Buffer.byteLength(next) <= 512 * 1024, 'Core catalog size limit exceeded');
writeFileSync(file, next);
console.log(`${name} ${version}: signed revision ${catalog.revision}`);
