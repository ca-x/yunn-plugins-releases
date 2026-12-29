import assert from 'node:assert/strict';
import {createHash,generateKeyPairSync,sign} from 'node:crypto';
import test from 'node:test';
import {release,update} from './effects.mjs';

function fixture() {
  const {publicKey, privateKey} = generateKeyPairSync('ed25519');
  const header = Buffer.from(JSON.stringify({schema:1,id:'yunn.effects',version:'0.1.0',revision:1,engine:1,kid:'yunn-publisher-1'}));
  const nonce = Buffer.alloc(12), ciphertext = Buffer.alloc(20), length = Buffer.alloc(4);
  length.writeUInt32BE(header.length);
  const signature = sign(null,Buffer.concat([Buffer.from('yunn.effects.v1\0'),length,header,nonce,ciphertext]),privateKey);
  const pack = () => Buffer.from(JSON.stringify(Object.fromEntries(Object.entries({header,nonce,ciphertext,signature})
    .map(([k,v])=>[k,v.toString('base64').replace(/=+$/,'')]))));
  const check = (tag='effects-v0.1.0', digest=createHash('sha256').update(pack()).digest('hex'))=>release(pack(),tag,digest,publicKey);
  return {check,ciphertext};
}

test('require publisher signature, tag and pinned release digest', () => {
  const {check,ciphertext} = fixture();
  assert.equal(check().id,'yunn.effects');
  assert.throws(()=>check('effects-v0.2.0'));
  assert.throws(()=>check(undefined,'0'.repeat(64)));
  ciphertext[0]++;
  assert.throws(()=>check(),/invalid publisher signature/);
});

test('retries are stable, renewal preserves the package, no forks or rollback', () => {
  const item = fixture().check();
  const expiry = Math.floor(Date.now()/1000) + 86400;
  const old = update(item,undefined,'publish',expiry);
  assert.equal(update(item,old,'publish',expiry+1),old);
  assert.deepEqual(update(item,old,'renew',expiry+1),{...old,expires:expiry+1});
  assert.throws(()=>update({...item,sha256:'0'.repeat(64)},old,'publish',expiry));
  assert.throws(()=>update({...item,revision:2},old,'publish',expiry));
  const next = update({...item,revision:2,version:'0.2.0'},old,'publish',expiry);
  assert.throws(()=>update(item,next,'publish',expiry));
  assert.throws(()=>update(item,next,'renew',expiry));
  assert.throws(()=>update({...item,revision:3},next,'publish',expiry));
});
