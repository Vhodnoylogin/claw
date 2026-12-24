"use strict";
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {chromium} = require(process.env.CLAW_PLAYWRIGHT || 'playwright');
const output = path.resolve(process.argv[2]);
const ready = JSON.parse(fs.readFileSync(path.join(output, 'READY.json'), 'utf8'));
const cases = [
  {label:'himbo', profile:'CLAW.HIMBO.5.8.Geometry1', human:'HIMBO-5.8/male/malebody_1.nif',
    wolf:'CLAW-0140/male/malebodywerewolf_0.nif', source:'PecsSize', target:'CLAWTorsoRibcageWidth', input:.6, gain:.15},
  {label:'3ba', profile:'CLAW.3BA.2.48.Geometry1', human:'3BA-2.48/female/femalebody_1.nif',
    wolf:'CLAW-0140/female/femalebodywerewolf_0.nif', source:'ChestWidth', target:'CLAWTorsoRibcageWidth', input:.6, gain:.15},
];
const report = {scope:'CLAW add-on and isolated Morphbench browser/WebGL; fixed NIFs',
  hostTreeSha256:ready.hostTreeSha256, pluginSha256:ready.packageSha256, inputs:ready.inputs, cases:[], errors:[]};
const digest = bytes => createHash('sha256').update(bytes).digest('hex');

async function run(page, test) {
  await page.addInitScript(() => {
    const writes = window.pairWrites = [];
    window.addEventListener('message', ({data}) => {
      if (data?.type !== 'morphbench-addon:request') return;
      if (data.method === 'previews.morphs.batch') {
        writes.push({method: data.method, revision: data.params.inputRevision,
          handles: data.params.updates.map(update => update.preview)});
      } else if (data.method === 'previews.morphs.set') {
        writes.push({method: data.method, preview: data.params.preview});
      }
    });
  });
  await page.goto(ready.url + '?mode=morphs&tab=sliders&addon=claw-human-link-dev-001', {waitUntil:'domcontentloaded'});
  const add = page.frameLocator('iframe.addon-frame');
  await add.locator('#profile option').nth(6).waitFor({state:'attached'});
  assert.equal(await add.locator('#profile option').count(), 7);
  await add.locator('#profile').selectOption(test.profile);
  for (const [id, suffix] of Object.entries({'#human-model':test.human, '#wolf-model':test.wolf})) {
    const options = await add.locator(id + ' option').evaluateAll(items => items.map(item => item.value));
    const option = options.find(name => name.endsWith(suffix));
    assert.ok(option, `${suffix} missing from ${JSON.stringify(options)}`);
    await add.locator(id).selectOption(option);
  }
  await add.locator('#open-pair').click();
  await add.locator('#pair-status').filter({hasText:'Pair ready'}).waitFor({state:'attached'});
  const grids = page.locator('.addon-preview-grid canvas');
  await grids.nth(1).waitFor({state:'visible'});
  assert.equal(await grids.count(), 2);
  await add.locator('#diagnostics > summary').click();
  await add.locator('#diagnostics summary').filter({hasText:'All current vertices and displacement from initial model'}).click();
  const downloadButton = page.locator('.addon-export-controls').getByRole('button', {name:'Download prepared file',exact:true});
  const download = async (control, fileName) => {
    await add.locator(control).click();
    if (control !== '#matrix-export') await add.locator('#export-download').click();
    await downloadButton.waitFor();
    const [event] = await Promise.all([page.waitForEvent('download'), downloadButton.click()]);
    const location = path.join(output, test.label + '-' + fileName);
    await event.saveAs(location);
    return location;
  };

  const geometry = async label => {
    await add.locator('#geometry-read').click();
    const file = await download('#geometry-export', label + '-geometry.json');
    const snapshot = JSON.parse(fs.readFileSync(file, 'utf8'));
    const role = key => {
      const shapes = snapshot.models[key].shapes;
      assert.ok(shapes.length > 0);
      assert.ok(shapes.every(s => s.vertices.length === 3*s.vertexCount && s.vertices.every(Number.isFinite)));
      return {count:shapes.reduce((total, s) => total + s.vertexCount, 0),
        sha256:digest(JSON.stringify(shapes.map(s => s.vertices))),
        maxDisplacement:Math.max(...shapes.map(s => s.maximumDisplacement))};
    };
    return {path:file, human:role('human'), wolf:role('wolf')};
  };
  const neutral = await geometry('neutral');
  const field = add.getByRole('spinbutton', {name:test.source + ' value',exact:true});
  await field.fill(String(test.input));
  await field.press('Tab');
  const moved = await geometry('slider');
  assert.notEqual(moved.human.sha256, neutral.human.sha256, 'human mesh responds to slider');
  assert.notEqual(moved.wolf.sha256, neutral.wolf.sha256, 'wolf mesh responds to same slider');

  const edge = await add.locator('#matrix-rows tr').evaluateAll((rows, [source,target]) => rows.findIndex(row =>
    row.querySelector('input[aria-label^="Human source edge"]').value === source &&
    row.querySelector('select[aria-label^="Wolf target edge"]').value === target), [test.source,test.target]);
  assert.ok(edge >= 0, 'separate rib cage edge visible');
  await add.locator('#matrix-filter').fill(test.source);
  const gain = add.getByRole('spinbutton',{name:`gain edge ${edge+1}`,exact:true});
  await gain.fill(String(test.gain));
  await gain.press('Tab');
  const edited = await geometry('edited');
  assert.equal(edited.human.sha256, moved.human.sha256, 'coefficient edits preserve human geometry');
  assert.notEqual(edited.wolf.sha256, moved.wolf.sha256, 'coefficient edit changes actual wolf geometry');
  const downloadFile = await download('#matrix-export','matrix.json');
  const matrix = JSON.parse(fs.readFileSync(downloadFile, 'utf8'));
  const rule = matrix.profile.rules.find(row => row.source === test.source && row.target === test.target);
  assert.equal(rule.gain, Math.fround(test.gain));
  await gain.fill('0.3');
  await gain.press('Tab');
  const changed = await geometry('changed');
  assert.notEqual(changed.wolf.sha256, edited.wolf.sha256, 'reimport control changes the wolf first');
  await add.locator('#matrix-import-toggle').click();
  await add.locator('#matrix-import').setInputFiles(downloadFile);
  const reloaded = await geometry('reloaded');
  assert.deepEqual(reloaded.human, edited.human, 'reloaded coefficient retains human slider');
  assert.deepEqual(reloaded.wolf, edited.wolf, 'reloaded coefficient restores identical wolf geometry');
  const writes = await page.evaluate(() => window.pairWrites);
  assert.ok(writes.length >= 4, 'four edits reached the host');
  const batch = writes[0].method === 'previews.morphs.batch';
  assert.ok(writes.every(write => write.method === writes[0].method));
  if (process.argv[3]) assert.equal(batch, process.argv[3] === 'batch');
  if (batch) {
    assert.equal(new Set(writes[0].handles).size, 2);
    for (const [index, write] of writes.entries()) {
      assert.equal(write.revision, index + 1);
      assert.deepEqual(write.handles, writes[0].handles);
    }
  }
  return {test, neutral, moved, edited, reloaded, exportedGain:rule.gain, matrix:downloadFile, writes};
}

(async()=>{
  const browser = await chromium.launch({executablePath:process.env.CLAW_CHROMIUM,
    headless:true,args:['--use-angle=swiftshader','--enable-unsafe-swiftshader']});
  try {
    report.browser=browser.version();
    for (const test of cases) {
      const page = await browser.newPage({viewport:{width:1600,height:950},acceptDownloads:true});
      page.setDefaultTimeout(12000);
      page.on('pageerror', error=>report.errors.push(String(error)));
      try { report.cases.push(await run(page, test)); }
      catch (error) {
        report.failure = String(error);
        report.lastPageText = (await page.frameLocator('iframe.addon-frame').locator('body').innerText({timeout:2000}).catch(()=>'' )).slice(0,3500);
        throw error;
      } finally { await page.close(); }
    }
    assert.deepEqual(report.errors, []);
  } finally {
    await browser.close();
    fs.writeFileSync(path.join(output,'BROWSER-RESULT.json'),JSON.stringify(report,null,2));
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
