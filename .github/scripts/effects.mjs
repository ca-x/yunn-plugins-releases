// Only a verified release's public metadata enters the market. No preset keys,
// decryption or executable service offers are involved.
import assert from 'node:assert/strict';
import {createHash, createPrivateKey, createPublicKey, sign, verify} from 'node:crypto';
import {existsSync, readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';

const format = 'yunn.effects.market.v1';
const id = 'yunn.effects';
const filename = `${id}.yne`;
const file = 'effects-v1.json';
const publicKey = hex => createPublicKey({key:{kty:'OKP',crv:'Ed25519',x:Buffer.from(hex,'hex').toString('base64url')},format:'jwk'});

export function release(bytes, tag, digest, publisher) {
  assert(bytes.length && bytes.length <= 96*1024);
  assert.equal(createHash('sha256').update(bytes).digest('hex'), digest);
  const env = JSON.parse(bytes);
  assert.deepEqual(Object.keys(env).sort(), ['ciphertext','header','nonce','signature']);
  const decode = field => {
    const value = Buffer.from(env[field], 'base64');
    assert.equal(value.toString('base64').replace(/=+$/, ''), env[field]);
    return value;
  };
  const header = decode('header'), nonce = decode('nonce'), data = decode('ciphertext');
  assert(header.length <= 1024 && nonce.length === 12 && data.length > 16 && data.length <= 65552);
  const length = Buffer.alloc(4);
  length.writeUInt32BE(header.length);
  const signed = Buffer.concat([Buffer.from('yunn.effects.v1\0'), length, header, nonce, data]);
  assert(verify(null, signed, publisher, decode('signature')), 'invalid publisher signature');
  const {version,revision} = JSON.parse(header);
  assert.deepEqual(JSON.parse(header), {schema:1,id,version,revision,engine:1,kid:'yunn-publisher-1'});
  assert(typeof version === 'string' && version.length <= 64 && /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(version));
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

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const {TAG, EXPECTED_SHA256, RELEASE_DIR, ISSUED, MODE} = process.env;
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
  const next = update(item,previous,MODE,Date.parse(ISSUED)/1000 + 366*86400);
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
