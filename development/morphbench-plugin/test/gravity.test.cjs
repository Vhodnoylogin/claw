"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { compare } = require("../src/web/gravity.js");

function fixture() {
  const nifSha256 = '1'.repeat(64);
  const model = {morphNames:["Belly"], morphValues:{Belly:0.5}, shapes:[]};
  const ref = {sex:"female", files:{"body.nif":nifSha256}, surfaces:{}};
  for (const name of ["body","fur_belly","body_CLAWChest","fur_chest"]) {
    model.shapes.push({name,nifSha256,vertexCount:1,baseVertices:[1,2,3],vertices:[1,2,2.5]});
    ref.surfaces[name] = {name,vertices:1,indices:[0],rest:[[1,2,3]],deltas:{Belly:[[0,0,-1]]}};
  }
  return {model,ref};
}

test("compares reference points with effective preview coefficients and separates mesh guides", () => {
  const {model,ref} = fixture();
  assert.equal(compare(model,ref).mode, "static");
  const hash = ref.files["test.xml"] = '2'.repeat(64);
  ref.physics = {file:"test.xml",sha256:hash,joints:[["a","b"],["c","d"]],
    setup:{source:{state:"ready",sha256:'3'.repeat(64)},joints:[null,{projection:{shift_gu:0}}]}};
  const result = compare(model,ref);
  assert.equal(result.points, 4);
  assert.equal(result.maxError, 0);
  assert.equal(result.joints, 2);
  assert.equal(result.projected, 1);
  ref.physics.setup.source.state = "unmatched";
  assert.throws(() => compare(model,ref), /animation/);
});

test("matches a recorded SE sample only with its exact selection and CPU stream", () => {
  const {model, ref} = fixture();
  Object.assign(ref, {enabled:[], skeleton:"skel", zero:false, supportFiles:{"support.xml":"xml"}});
  const report = {run:"measurement", sex:ref.sex, enabled:[], zero:false, skeleton:ref.skeleton,
    evidence:{route:"static"}, files:ref.files, supportFiles:ref.supportFiles, morphs:{Belly:.5},
    probe:Object.fromEntries(model.shapes.map(s => [s.name, {indices:[0], cpu:[s.vertices]}]))};
  assert.deepEqual(compare(model, ref, report).game, {run:"measurement", channels:1, points:4, maxError:0});
  for (const mutate of [
    r => {r.files["body.nif"] = "other";}, r => {r.supportFiles = {};},
    r => {r.sex = "male";}, r => {r.evidence.route = "solver";}, r => {r.zero = true;},
    r => {r.skeleton = "other";}, r => {r.enabled = ["CLAW Belly Motion"];},
    r => {r.morphs.Belly = .49;}, r => {delete r.morphs.Belly;},
    r => {r.probe.body.cpu[0][2] += .002;}, r => {r.probe.body.cpu[0][2] = NaN;},
    r => {r.probe.body.indices = [1];}, r => {delete r.probe.fur_chest;}
  ]) {
    const bad = structuredClone(report);
    mutate(bad);
    assert.throws(() => compare(model, ref, bad), /Game|game/);
  }
});

test("distinguishes the fallback and separate motion choices for one NIF", () => {
  const { model, ref } = fixture();
  Object.assign(ref, {installed:["CLAW Belly Motion"], enabled:[], fallback:true});
  assert.equal(compare(model,ref).fallback, true);
  const hash = ref.files["test.xml"] = "2".repeat(64);
  ref.physics = {file:"test.xml", sha256:hash, joints:[["a","CLAW Belly Motion"]]};
  assert.throws(() => compare(model,ref), /fallback/);
  ref.fallback = false;
  ref.enabled = ref.installed;
  assert.deepEqual(compare(model,ref).effects, ["abdomen"]);
  ref.physics.joints[0][1] = "NPC L Breast P1";
  assert.throws(() => compare(model,ref), /selection/);
  ref.enabled = ref.installed = ["NPC L Breast P1"];
  assert.deepEqual(compare(model,ref).effects, ["breast"]);
});

test("refuses mismatched files, samples, geometry and absent morphs", () => {
  for (const mutate of [
    (m,r) => {r.files["other.nif"] = '8'.repeat(64);},
    m => {delete m.shapes[0].nifSha256;},
    m => {m.shapes[2].vertices[2] += .01;},
    m => {m.shapes[3].baseVertices[0] = 4;},
    m => {m.shapes.push(m.shapes[1]);},
    m => {m.morphNames.length = 0;},
    m => {m.morphValues.Belly = NaN;},
    (m,r) => {r.surfaces.body.indices = [];},
    (m,r) => {r.surfaces.body.indices = [1];}
  ]) {
    const {model,ref} = fixture();
    mutate(model,ref);
    assert.throws(() => compare(model,ref));
  }
});
