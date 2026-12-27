"use strict";
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const {createHash} = require('node:crypto');
const {isDeepStrictEqual} = require('node:util');
const output = path.resolve(process.argv[2]);
const addon = path.join(output, 'plugins', 'claw-comparison');
require(path.join(addon, 'matrix-kernel.js'));
const core = require(path.join(addon, 'core.js'));
const browser = JSON.parse(fs.readFileSync(path.join(output, 'BROWSER-RESULT.json')));
const catalog = JSON.parse(fs.readFileSync(path.join(output, 'catalog.json')));
const native = path.resolve(process.argv[3]);
const bits = number => { assert.ok(Number.isFinite(number)); const bytes = Buffer.alloc(4); bytes.writeFloatLE(number); return bytes.readUInt32LE(); };
const checks = [];
assert.equal(browser.cases.length, 2);

for (const item of browser.cases) {
  const edited = core.validateMatrix(JSON.parse(fs.readFileSync(item.matrix)).profile);
  const initial = core.validateMatrix(catalog.profiles.find(profile=>profile.id === edited.id));
  const rulesDiff = edited.rules.flatMap((rule, index)=> isDeepStrictEqual(rule,initial.rules[index]) ? [] : [index]);
  assert.equal(edited.rules.length, initial.rules.length);
  assert.equal(rulesDiff.length, 1, 'single coefficient changes only its matching rule');
  const expectedIndex = initial.rules.findIndex(rule=> rule.source === item.test.source && rule.target === item.test.target);
  assert.equal(rulesDiff[0], expectedIndex);
  assert.deepEqual(edited.rules[expectedIndex], {...initial.rules[expectedIndex], gain:item.exportedGain});

  const states = [['neutral', initial], ['moved', initial], ['edited', edited], ['reloaded', edited]];
  if (item.probe) states.push(['probe', initial]);
  for (const [step, profile] of states) {
    const capture = JSON.parse(fs.readFileSync(item[step].path));
    const human = capture.models.human.morphValues;
    const wolf = capture.models.wolf.morphValues;
    const xml = path.join(output, `${item.test.label}-${step}-native-matrix.xml`);
    fs.writeFileSync(xml, core.exportMatrix(profile));
    const weight = item[step].weight ?? .5;
    const traits = item[step].traits ?? {};
    const input = [...Object.entries(human), ...Object.entries(traits), ['$actor.weight', weight]].map(([name,value])=>name+'\t'+Math.fround(value)).join('\n')+'\n';
    const nativeRun = spawnSync(native, ['matrix',xml,profile.id], {input,encoding:'utf8'});
    assert.equal(nativeRun.status, 0, nativeRun.stderr);
    const expectation = JSON.parse(nativeRun.stdout);
    const wasm = core.evaluateMatrix(profile,human,weight,traits).values;
    for (const [target, value] of Object.entries(wasm)) {
      assert.equal(bits(expectation[target]), bits(value), `${step}/${profile.id}/${target} native-WASM`);
      assert.equal(bits(wolf[target] ?? 0), bits(value), `${step}/${profile.id}/${target} browser-WASM`);
    }
    for (const [target, value] of Object.entries(wolf)) {
      if (!Object.hasOwn(wasm,target)) assert.equal(value,0, `${step}/${profile.id}/${target} unrelated actual preview write`);
    }
    checks.push({case:item.test.label, step, targets:Object.keys(wasm).length, weight,
      belly:wolf.CLAWTorsoBellyRound || 0, breast:wolf.CLAWTorsoBreastSize || 0,
      browserRibWidth:wolf[item.test.target] || 0, wasmRibWidth:wasm[item.test.target] || 0,
      nativeRibWidth:expectation[item.test.target] || 0, matchedFloat32:true});
  }
}

fs.writeFileSync(path.join(output, 'NATIVE-BROWSER-PARITY.json'), JSON.stringify({
  scope:'Actual browser readbacks and exported matrix, embedded WASM, and independent native CLI; fixed geometry',
  native, nativeSha256:createHash('sha256').update(fs.readFileSync(native)).digest('hex'),
  packagedAddonSha256:browser.pluginSha256, hostTreeSha256:browser.hostTreeSha256, checks
},null,2));
