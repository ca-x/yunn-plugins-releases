// Compile and verify both .nshpkg files with native-pages before this step.
// Keep network operations, page signing and market signing in separate steps.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createPrivateKey,createPublicKey,sign} from 'node:crypto';
import {mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {authenticated,compare,digestOf,encode,publicKey,release,sealed,versionParts} from './effects.mjs';

const repo = 'ca-x/yunn-plugins-releases';
const file = 'yunn.effects.yne';
const sums = 'SHA256SUMS';
const max = 96*1024;

export function validate(manifest,tag,previous) {
  const {version,revision,dataTag,dataSha256} = manifest;
  assert.deepEqual(manifest,{id:'tech.yunn.effects',version,revision,dataTag,dataSha256});
  assert.equal(tag,`effects-v${version}`);
  assert(versionParts(version)?.every(n => n < 100000) && compare(version,'0.1.2') >= 0);
  assert(Number.isSafeInteger(revision) && revision >= 3);
  assert.equal(previous.format,'yunn.effects.market.v1');
  assert.equal(previous.id,'yunn.effects');
  assert(revision > previous.revision && compare(version,previous.version)>0,'release must advance the signed market');
  assert.match(dataSha256,/^[a-f0-9]{64}$/);
  assert(['effects-v','effects-data-v'].some(prefix => dataTag.startsWith(prefix) && versionParts(dataTag.slice(prefix.length))), 'expected a raw data release');
}

function dataProof(m,data,publisher) {
  assert.equal(digestOf(data),m.dataSha256,'changed data');
  const proof = sealed(data,publisher);
  assert(m.dataTag === `effects-data-v${proof.version}` || m.dataTag === `effects-v${proof.version}`,'data version mismatch');
  assert(m.revision >= proof.revision && compare(m.version,proof.version)>=0,'data newer than bundle');
}

export function contents(m,data,pages,publisher) {
  dataProof(m,data,publisher);
  const {version,revision} = m;
  const [desktop,android] = pages.map(bytes => {
    assert(bytes.length && bytes.length <= 65536,'page size');
    return encode(bytes);
  });
  assert(desktop && android && desktop !== android && pages.length === 2,'expected two distinct pages');
  return JSON.stringify({format:'yunn.effects.bundle.v1',id:'yunn.effects',version,revision,data:encode(data),desktop,android});
}

export function envelope(payload,signature) {
  const bytes = Buffer.from(JSON.stringify({payload,signature:signature.toString('hex')})+'\n');
  assert(bytes.length <= max,'combined package exceeds 96 KiB');
  return bytes;
}

export function artifacts(info,tag,draft,sha256) {
  assert.equal(info.tag_name,tag);
  assert.equal(info.draft,draft);
  assert.equal(info.prerelease,false);
  assert.deepEqual(info.assets.map(a => a.name).sort(),[sums,file]);
  for (const a of info.assets) {
    assert(a.state === 'uploaded' && a.size > 0 && a.size <= (a.name === file ? max : 1024));
    assert.match(a.digest,/^sha256:[a-f0-9]{64}$/);
    if (a.name === file) assert.equal(a.digest,`sha256:${sha256}`);
  }
  return info.assets;
}

function readAssets(dir,assets) {
  const read = name => {
    const bytes = readFileSync(join(dir,name));
    const a = assets.find(a => a.name === name);
    assert.equal(bytes.length,a.size);
    assert.equal(`sha256:${digestOf(bytes)}`,a.digest);
    return bytes;
  };
  const bytes = read(file);
  assert.equal(read(sums).toString().trim(),`${digestOf(bytes)}  ${file}`);
  return bytes;
}

const gh = (...args) => {
  assert(!process.env.SERVICES_SIGNING_KEY && !process.env.NATIVE_PAGES_SIGNING_KEY);
  return execFileSync('gh',args,{encoding:'utf8',timeout:90_000});
};
const get = path => JSON.parse(gh('api',`repos/${repo}/releases/${path}`));
const key = name => publicKey(readFileSync(name,'utf8').trim());

function publish(m,tag,version,dir,market,publisher) {
  const {REVISION,GITHUB_SHA} = process.env;
  for (const sha of [REVISION,GITHUB_SHA]) assert.match(sha,/^[0-9a-f]{40}$/);
  const bytes = readFileSync(join(dir,file));
  const digest = digestOf(bytes);
  const item = release(bytes,tag,digest,publisher,market);
  assert.equal(item.revision,m.revision);
  assert.equal(digestOf(Buffer.from(authenticated(JSON.parse(bytes),market).data,'base64')),m.dataSha256);
  assert.equal(readFileSync(join(dir,sums),'utf8'),`${digest}  ${file}\n`);
  const notes = `Core ≥ 0.3.70 · Desktop / Android ≥ 0.3.66. 在 Core 插件市场安装或更新一次。原生预设选择器随音效包更新，不需要额外安装客户端插件。\n\nSource: ${REVISION}. Revision: ${m.revision}. Data: ${m.dataTag} (${m.dataSha256}).`;
  // Never update a previous release or overwrite an attachment. An interrupted
  // upload leaves a draft, not an incomplete candidate for the market timer.
  gh('release','create',tag,'-R',repo,'--draft','--latest=false','--target',GITHUB_SHA,
    '--title',`韵声音效 ${version}`,'--notes',notes,join(dir,file),join(dir,sums));
  const id = gh('release','view',tag,'-R',repo,'--json','databaseId','-q','.databaseId').trim();
  assert.match(id,/^[1-9][0-9]+$/);
  const draft = get(id);
  assert.equal(draft.target_commitish,GITHUB_SHA);
  readAssets(dir,artifacts(draft,tag,true,digest));
  gh('release','edit',tag,'-R',repo,'--draft=false','--latest=false');
  const result = get(id);
  readAssets(dir,artifacts(result,tag,false,digest));
  console.log(`${result.html_url} · sha256=${digest}`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const {TAG,MANIFEST,WORK,PAGES} = process.env;
  const m = JSON.parse(readFileSync(MANIFEST));
  const market = key('services.pub'), publisher = key('publisher.pub');
  validate(m,TAG,authenticated(JSON.parse(readFileSync('effects-v1.json')),market));
  const data = join(WORK,'data'), out = join(WORK,'out');
  const mode = process.argv[2];
  if (mode === 'prepare') {
    const assets = artifacts(get(`tags/${m.dataTag}`),m.dataTag,false,m.dataSha256);
    mkdirSync(data);
    gh('release','download',m.dataTag,'-R',repo,'-D',data,'-p',file,'-p',sums);
    dataProof(m,readAssets(data,assets),publisher);
    console.log(`Pinned ${m.dataTag} · ${m.dataSha256}`);
  } else if (mode === 'publish') {
    publish(m,TAG,m.version,out,market,publisher);
  } else {
    assert(mode === 'check' || mode === 'seal');
    const pages = ['desktop','android'].map(host => readFileSync(join(PAGES,host+'.nshpkg')));
    const payload = contents(m,readFileSync(join(data,file)),pages,publisher);
    console.log(`Verified ${TAG} · revision ${m.revision} · ${envelope(payload,Buffer.alloc(64)).length} bytes`);
    if (mode === 'seal') {
      assert(!process.env.GH_TOKEN && !process.env.NATIVE_PAGES_SIGNING_KEY);
      const signer = createPrivateKey(process.env.SERVICES_SIGNING_KEY);
      assert(createPublicKey(signer).equals(market));
      const bytes = envelope(payload,sign(null,Buffer.from(payload),signer));
      const {sha256} = release(bytes,TAG,digestOf(bytes),publisher,market);
      mkdirSync(out);
      writeFileSync(join(out,file),bytes,{flag:'wx'});
      writeFileSync(join(out,sums),`${sha256}  ${file}\n`,{flag:'wx'});
    }
  }
}
