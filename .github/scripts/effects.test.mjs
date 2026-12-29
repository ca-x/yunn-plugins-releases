import assert from 'node:assert/strict';
import {createHash,generateKeyPairSync,sign} from 'node:crypto';
import test from 'node:test';
import {latest,reconcile,release,update} from './effects.mjs';

function fixture() {
  const {publicKey, privateKey} = generateKeyPairSync('ed25519');
  const header = Buffer.from(JSON.stringify({schema:2,id:'yunn.effects',version:'0.1.0',revision:1,engine:1,kid:'yunn-publisher-1'}));
  const nonce = Buffer.alloc(12), ciphertext = Buffer.alloc(20), length = Buffer.alloc(4);
  length.writeUInt32BE(header.length);
  const keyBox = Buffer.alloc(148, 3);
  const hash = createHash('sha256').update(Buffer.concat([Buffer.from('yunn.effects.v2\0'),length,header,nonce,ciphertext])).digest();
  const signature = sign(null,Buffer.concat([Buffer.from('yunn.effects.grant.v2\0'),hash,keyBox]),privateKey);
  const pack = () => Buffer.from(JSON.stringify(Object.fromEntries(Object.entries({header,nonce,ciphertext,keyBox,signature})
    .map(([k,v])=>[k,v.toString('base64').replace(/=+$/,'')]))));
  const check = (tag='effects-v0.1.0', digest=createHash('sha256').update(pack()).digest('hex'))=>release(pack(),tag,digest,publicKey);
  return {check,ciphertext,keyBox};
}

test('require publisher signature, tag and pinned release digest', () => {
  const {check,ciphertext,keyBox} = fixture();
  assert.equal(check().id,'yunn.effects');
  assert.throws(()=>check('effects-v0.2.0'));
  assert.throws(()=>check(undefined,'0'.repeat(64)));
  keyBox[0]++;
  assert.throws(()=>check(),/invalid publisher signature/);
  keyBox[0]--;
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

const published = (version, fields={}) => ({
  tag_name:`effects-v${version}`, draft:false, prerelease:false, assets:[
    {name:'yunn.effects.yne',state:'uploaded',size:3093,digest:`sha256:${'a'.repeat(64)}`},
    {name:'SHA256SUMS',state:'uploaded',size:83},
  ], ...fields,
});

test('pick the highest stable version by number, independent of release order', () => {
  assert.deepEqual(latest([
    published('1.0.0',{draft:true}),published('1.2.0',{prerelease:true}),published('1.2.0-rc'),
    published('0.10.0'),published('0.9.9'),published('01.0.0'),published('4294967296.0.0'),
    published('1.1.0',{tag_name:'lyrics-v1.1.0'}),
  ]),{tag:'effects-v0.10.0',sha256:'a'.repeat(64)});
});

test('incomplete or ambiguous latest releases do not select a fallback', () => {
  const first = published('0.1.0');
  assert.throws(()=>latest([]));
  assert.throws(()=>latest([first,first]));
  assert.throws(()=>latest([first,published('0.2.0',{assets:[]})]));
  for (const change of [{state:'starter'},{size:98305},{digest:null},{digest:'sha256:bad'}]) {
    const next = published('0.2.0');
    Object.assign(next.assets[0],change);
    assert.throws(()=>latest([first,next]));
  }
});

test('auto-publish once, renew only near expiry and reject a changed digest', () => {
  const item = fixture().check(), now = Math.floor(Date.now()/1000);
  const old = reconcile(item, undefined, now), due = old.expires - 30*86400;
  assert.equal(reconcile(item, old, due-1),old);
  const renewed = reconcile(item,old,due);
  assert(renewed.expires > old.expires);
  assert.equal(reconcile(item,renewed,due),renewed);
  assert.throws(()=>reconcile({...item,sha256:'a'.repeat(64)},old,due));
  const next = reconcile({...item,revision:2,version:'0.2.0'},old,due);
  assert.equal(next.revision,2);
  assert.throws(()=>reconcile(item,next,due));
});
