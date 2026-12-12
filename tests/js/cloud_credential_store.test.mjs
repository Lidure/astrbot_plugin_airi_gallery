import test from 'node:test';
import assert from 'node:assert/strict';
import { CREDENTIAL_KEY, readCredential, writeCredential } from '../../pages/zz_cloud/credential_store.mjs';

class Storage {
  constructor() { this.items = new Map(); }
  getItem(key) { return this.items.get(key) ?? null; }
  setItem(key, value) { this.items.set(key, value); }
  removeItem(key) { this.items.delete(key); }
}
const cfg = { platform: 'github', owner: 'owner', repo: 'gallery', branch: 'main', token: 'fake-test-token' };
const setup = () => {
  const s = new Storage(), l = new Storage();
  return {s, l, session: () => s, local: () => l};
};

test('default and memory mode do not persist a credential', () => {
  const {s,l,session,local} = setup();
  assert.deepEqual(readCredential(cfg,session,local), {token:'', credentialMode:'session'});
  assert.equal(writeCredential(cfg,'memory',session,local).ok,true);
  assert.equal(s.getItem(CREDENTIAL_KEY),null);
  assert.equal(l.getItem(CREDENTIAL_KEY),null);
});
test('session survives reload but not a fresh session', () => {
  const {s,l,session,local} = setup();
  assert.equal(writeCredential(cfg,'session',session,local).ok,true);
  assert.equal(readCredential(cfg,session,local).token,cfg.token);
  assert.equal(l.getItem(CREDENTIAL_KEY),null);
  assert.equal(readCredential(cfg,()=>new Storage(),local).token,'');
});
test('explicit persistent mode survives a fresh session; repository and branch must match', () => {
  const {s,l,session,local} = setup();
  assert.equal(writeCredential(cfg,'persistent',session,local).ok,true);
  assert.equal(s.getItem(CREDENTIAL_KEY),null);
  assert.deepEqual(readCredential(cfg,()=>new Storage(),local),{token:cfg.token,credentialMode:'persistent'});
  for (const changed of [{repo:'other'},{branch:'other'},{platform:'gitee'},{owner:'other'}]) {
    assert.equal(readCredential({...cfg,...changed},session,local).token,'');
  }
});
test('changing mode removes the old record and clearing removes both', () => {
  const {s,l,session,local} = setup();
  writeCredential(cfg,'persistent',session,local);
  writeCredential(cfg,'session',session,local);
  assert.equal(l.getItem(CREDENTIAL_KEY),null);
  writeCredential(cfg,'memory',session,local);
  assert.equal(s.getItem(CREDENTIAL_KEY),null);
  writeCredential(cfg,'persistent',session,local);
  assert.equal(writeCredential({...cfg,token:''},'session',session,local).ok,true);
  assert.equal(s.getItem(CREDENTIAL_KEY),null);
  assert.equal(l.getItem(CREDENTIAL_KEY),null);
});
test('invalid data or blocked storage never throws or claims successful persistence', () => {
  const {s,l,session,local} = setup();
  l.setItem(CREDENTIAL_KEY,'invalid');
  assert.equal(readCredential(cfg,session,local).token,'');
  const blocked = ()=>{throw Error('blocked');};
  assert.deepEqual(writeCredential(cfg,'persistent',session,blocked),{ok:false,credentialMode:'memory'});
  assert.equal(readCredential(cfg,blocked,blocked).token,'');
  l.setItem = ()=>{throw Error('quota');};
  assert.deepEqual(writeCredential(cfg,'persistent',session,local),{ok:false,credentialMode:'memory'});
});
