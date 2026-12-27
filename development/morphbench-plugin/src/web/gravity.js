/* Match the preview to the points also used by the in-game Geometry observer. */
;(function (global) {
  "use strict";
  function check(value, message) { if (!value) throw new Error(message); }
  const surfaces = ["body", "fur_belly", "body_CLAWChest", "fur_chest"];
  function gameSample(model, ref, report) {
    const sameFiles = (left, right) => left && right && Object.keys(left).length === Object.keys(right).length
      && Object.entries(left).every(([name, hash]) => right[name] === hash);
    const route = ref.fallback ? "missing-provider" : ref.physics ? "solver" : "static";
    check(typeof report.run === "string" && report.run && report.sex === ref.sex && report.zero === ref.zero
      && report.skeleton === ref.skeleton && report.evidence?.route === route
      && JSON.stringify(report.enabled) === JSON.stringify(ref.enabled)
      && sameFiles(ref.files, report.files) && sameFiles(ref.supportFiles ?? {}, report.supportFiles ?? {}),
      "Game report uses different assets, gravity settings or provider.");
    const channels = new Set(surfaces.flatMap(name => Object.keys(ref.surfaces[name].deltas)));
    check(report.morphs && Object.keys(report.morphs).length === channels.size && channels.size > 0,
      "Game report has an incomplete set of morphs.");
    for (const key of channels) {
      check(Number.isFinite(report.morphs[key]) && report.morphs[key] === (model.morphValues[key] ?? 0),
        "Game morph differs from preview: " + key);
    }
    check(report.probe && Object.keys(report.probe).length === surfaces.length, "Incomplete game surfaces.");
    return {run:report.run, channels:channels.size, maxError:0};
  }
  function compare(model, ref, report = null) {
    check(ref && ["female", "male"].includes(ref.sex) && ref.files && ref.surfaces, "Invalid gravity reference.");
    const paths = Object.keys(ref.files).filter(path => path.toLowerCase().endsWith(".nif"));
    const expected = ref.files[paths[0]];
    check(paths.length && /^[0-9a-f]{64}$/.test(expected) && paths.every(path => ref.files[path] === expected),
      "Expected a single NIF identity across the model aliases.");
    const game = report === null ? null : gameSample(model, ref, report);
    let points = 0, maxError = 0;
    for (const name of surfaces) {
      const matches = model.shapes.filter(s => s.name === name), probe = ref.surfaces[name];
      check(matches.length === 1 && probe && probe.name === name, "Missing or ambiguous surface " + name);
      const shape = matches[0];
      check(shape.nifSha256 === expected, "Wrong NIF or host missing NIF identity for " + name);
      const ids = probe.indices;
      check(probe.vertices === shape.vertexCount && Array.isArray(ids) && ids.length && ids.length <= 128 &&
        new Set(ids).size === ids.length && probe.rest.length === ids.length, "Invalid sample for " + name);
      const channels = Object.entries(probe.deltas);
      const observed = game && report.probe[name];
      if (game) {
        check(observed && JSON.stringify(observed.indices) === JSON.stringify(ids)
          && Array.isArray(observed.cpu) && observed.cpu.length === ids.length
          && observed.cpu.every(p => Array.isArray(p) && p.length === 3 && p.every(Number.isFinite)),
          "Game vertex selection differs on " + name);
      }
      for (const [key, delta] of channels) {
        check(model.morphNames.includes(key) && delta.length === ids.length, "Missing or incompatible TRI channel " + key);
      }
      for (const [i, index] of ids.entries()) {
        check(Number.isInteger(index) && index >= 0 && index < shape.vertexCount, "Invalid vertex index");
        for (let axis = 0; axis < 3; axis++) {
          const rest = probe.rest[i][axis], offset = 3 * index + axis;
          check(Number.isFinite(rest) && Math.abs(shape.baseVertices[offset] - rest) < 0.00003, "Rest mismatch on " + name);
          let value = rest;
          for (const [key, deltas] of channels) {
            const delta = deltas[i][axis], amount = model.morphValues[key] ?? 0;
            check(Number.isFinite(delta) && Number.isFinite(amount), "Invalid TRI value");
            value += delta * amount;
          }
          maxError = Math.max(maxError, Math.abs(shape.vertices[offset] - value));
          check(maxError < 0.001, "TRI mismatch on " + name + " at vertex " + index);
          if (game) {
            game.maxError = Math.max(game.maxError, Math.abs(shape.vertices[offset] - observed.cpu[i][axis]));
            check(game.maxError < 0.001, "Game CPU position differs on " + name + " at vertex " + index);
          }
        }
        points++;
      }
    }
    const physics = ref.physics, setup = physics?.setup;
    const result = {nifSha256: expected, points, maxError, mode: "static", joints: 0, projected: 0, conditional: 0};
    if (game) result.game = {...game, points};
    check(physics || (!ref.zero && !ref.enabled?.length), "Missing active physics reference.");
    if (ref.fallback) {
      check(!physics && !ref.zero && !ref.enabled?.length && ref.installed?.length,
        "Inconsistent fallback reference.");
      result.fallback = true;
    }
    if (physics) {
      check(physics.sha256 === ref.files[physics.file] && /^[0-9a-f]{64}$/.test(physics.sha256)
        && Array.isArray(physics.joints) && physics.joints.length, "Missing physics reference.");
      const names = new Set(physics.joints.map(pair => pair[1]));
      if (ref.enabled) check(ref.enabled.length === names.size && [...names].every(n => ref.enabled.includes(n)),
        "Joint selection differs from the enabled drivers.");
      if (physics.gravity) check(Object.keys(physics.gravity).length === names.size
        && [...names].every(n => physics.gravity[n] === (ref.zero ? 0 : 1)), "Wrong gravity factor.");
      result.effects = [names.has("CLAW Belly Motion") && "abdomen", names.has("NPC L Breast P1") && "breast"].filter(Boolean);
      result.mode = ref.zero ? "zero gravity control" : "gravity";
      result.joints = physics.joints.length;
      if (setup) {
        check(setup.source?.state === "ready" && /^[0-9a-f]{64}$/.test(setup.source.sha256)
          && setup.joints.length === result.joints, "Invalid animation reference.");
        result.hkxSha256 = setup.source.sha256;
        result.projected = setup.joints.filter(j => j && Number.isFinite(j.projection?.shift_gu)).length;
        result.conditional = setup.joints.filter(j => j && Object.keys(j.attachments || {}).length).length;
      }
    }
    return result;
  }
  if (typeof module !== "undefined" && module.exports) module.exports = { compare };
  else global.CLAWGravity = Object.freeze({ compare });
})(typeof window === "undefined" ? globalThis : window);
