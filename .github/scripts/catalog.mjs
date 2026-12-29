// Only data from the release crosses the signing boundary. Never load package code.
import assert from 'node:assert/strict';
import { createHash, createPrivateKey, createPublicKey, sign, verify } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const { TAG, MODE, RELEASE_DIR, EXPECTED_SUMS, ISSUED } = process.env;
assert(['publish', 'renew'].includes(MODE));
const tag = /^(lx|mygo)-v(\d+\.\d+\.\d+)$/.exec(TAG);
assert(tag, 'Invalid service tag');
const [, slug, version] = tag;
const id = `tech.yunn.${slug}`;
const name = slug === 'lx' ? '洛雪 · LX' : 'MyGo Music';
const parts = version.split('.').map(Number);
assert(parts.join('.') === version && parts.every(n => n <= 0xffffffff));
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
const payload = JSON.stringify(catalog);
const signature = sign(null, Buffer.from(payload), key);
assert(verify(null, Buffer.from(payload), pub, signature));
writeFileSync(file, JSON.stringify({payload, signature:signature.toString('hex')})+'\n');
console.log(`${name} ${version}: signed revision ${catalog.revision}`);
