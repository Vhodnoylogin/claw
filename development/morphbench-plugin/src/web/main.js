;(function () {
  "use strict";
  const el = id => document.getElementById(id);
  const catalog = window.CLAWMorphCatalog, core = window.CLAWLink, input = window.CLAWInput, sdk = window.MorphbenchAddon;
  let controller = null, supported = false, busy = false, inputRevision = 0, presets = [], modelRoot;
  let provenance = Object.create(null), inputLabel = "Manual preview coefficients";
  let matrix = null, matrixEdited = false, matrixPending = true, matrixInvalid = false, reference = null, geometry = null, geometrySupported = false;
  const exportPageBytes = 32 * 1024;
  let exportSnapshot = null, exportPage = 0;
  let downloadSupported = false;
  const sliderRows = []; let sliderPairKey = null;
  const matrixControls = [];
  const traitRows = []; let traitNamesKey = null;
  function status(message, error = false) { el("status").textContent = message; el("status").className = error ? "error" : ""; }
  function showError(error) {
    if (error.code === "superseded") return;
    const missingHuman = error.message.includes("Human model is missing input morph:");
    if (missingHuman) el("human-options").open = true;
    status((error.code ? error.code + ": " : "") + error.message +
      (missingHuman ? " Use Reset human morphs in Human presets, weight and other inputs below, then move the new body's sliders." : ""), true);
  }
  function format(value) { return Number(value.toPrecision(9)).toString(); }
  function values() { return core.parseHuman(el("human").value); }
  function humanTraits() { return core.validateTraits(JSON.parse(el("human-traits").value || "{}")); }
  function actorWeight() {
    if (!String(el("actor-weight").value).trim()) throw new Error("Enter an explicit normalized actor weight.");
    return core.validateActorWeight(Number(el("actor-weight").value));
  }
  function selectedPair() {
    const pair = controller && controller.pair;
    return pair && pair.profileId === el("profile").value &&
      pair.human.name === el("human-model").value && pair.wolf.name === el("wolf-model").value ? pair : null;
  }
  function buttons() {
    const pair = controller && controller.pair, selected = selectedPair();
    el("open-pair").disabled = !supported || busy || !el("human-model").value || !el("wolf-model").value;
    el("close-pair").disabled = !supported || busy || (!pair && !controller.failedCleanup.length);
    el("refresh-models").disabled = !supported || busy;
    for (const id of ["profile", "human-model", "wolf-model", "import", "human", "preset", "weight", "actor-weight", "human-traits", "sidebar-role"]) el(id).disabled = busy;
    for (const row of sliderRows) { row.range.disabled = busy || !selected; row.number.disabled = busy || !selected; }
    for (const row of traitRows) { row.available.disabled = busy; row.number.disabled = busy || !row.available.checked; }
    for (const id of ["matrix-import", "matrix-paste", "matrix-paste-load", "matrix-reset", "matrix-add", "matrix-constant", "matrix-import-toggle", "human-reset"]) el(id).disabled = busy;
    for (const { node, locked } of matrixControls) node.disabled = busy || locked;
    el("geometry-read").disabled = !selected || busy || !geometrySupported;
    el("geometry-export").disabled = !geometry;
    el("export-download").disabled = !downloadSupported || !exportSnapshot;
    el("matrix-apply-status").textContent = !selected ? "Open a matching pair in Model settings to preview changes." :
      matrixPending ? "Preview update pending; the last acknowledged result remains visible." :
      "Both previews are up to date. Valid edits update automatically.";
    el("workspace-summary").textContent = selected ? matrix.family + " · " + matrix.sex + " · two models connected" : "Choose a human family and two model files";
  }
  function cell(row, value, tag) { const node = document.createElement(tag || "td"); node.textContent = value; row.appendChild(node); }
  function calculate() {
    const vector = values(), weight = actorWeight(), traits = humanTraits(), result = core.evaluateMatrix(matrix, vector, weight, traits);
    renderTraits(traits);
    el("human-traits-status").textContent = result.unavailableTraits.length ?
      "Unavailable inputs use shared neutral arithmetic: " + result.unavailableTraits.join(", ") + ". These are not captured zeros." :
      "Every human trait used by this matrix has an explicit value. Values entered here are preview declarations, not proof of game capture.";
    el("profile-info").textContent = result.profile.id + " \u00b7 " + result.profile.sex + " \u00b7 " + result.profile.calibration;
    const nonzero = result.unmapped.filter(name => vector[name] !== 0);
    el("unmapped").textContent = nonzero.length ? "Human-only nonzero inputs, preserved in the human preview: " +
      nonzero.map(name => name + "=" + format(vector[name])).join(", ") : "No nonzero human-only inputs in this vector.";
    el("unmapped-names").textContent = result.unmapped.length ? "All input names outside the wolf mapping (" +
      result.unmapped.length + "): " + result.unmapped.join(", ") : "";
    el("input-provenance").textContent = inputLabel + ". " + Object.keys(provenance).length +
      " per-name provenance entries retained. Unspecified names are preview zeros, not measured game observations.";
    el("results").replaceChildren();
    for (const data of result.rows) {
      const details = document.createElement("details"), summary = document.createElement("summary");
      summary.textContent = data.target + " = " + format(data.value); details.appendChild(summary);
      const equation = document.createElement("p"); equation.textContent = data.contributions.length ?
        "Raw sum " + format(data.rawSum) + " \u2192 clamp [0, 1] " + format(data.clamped) + " \u00d7 cap " + format(data.cap) + " = " + format(data.value) :
        "No source rules for this body target. Linked baseline is zero."; details.appendChild(equation);
      const table = document.createElement("table"), head = document.createElement("tr");
      ["Source", "Function", "Input", "Transformed", "Gain", "Contribution"].forEach(label => cell(head, label, "th")); table.appendChild(head);
      for (const contribution of data.contributions) { const row = document.createElement("tr"); cell(row, contribution.source || "Constant");
        cell(row, (contribution.function || "linear") + (contribution.exponent ? " ^" + contribution.exponent : ""));
        [contribution.input, contribution.transformed ?? contribution.input, contribution.gain, contribution.contribution].forEach(value => cell(row, format(value))); table.appendChild(row); }
      details.appendChild(table); el("results").appendChild(details);
    }
    const canonical = core.evaluate(catalog, el("profile").value, vector, weight, traits);
    const comparison = input.compareWolf(result.values, reference || canonical.values);
    el("comparison-head").replaceChildren(); const heading = document.createElement("tr");
    ["Wolf target", "Calculated", reference ? "Reference snapshot" : "Canonical matrix", "Difference"].forEach(label => cell(heading, label, "th")); el("comparison-head").appendChild(heading);
    el("comparison-rows").replaceChildren();
    for (const data of comparison.rows) { const row = document.createElement("tr"); cell(row, data.target);
      [data.value, data.reference, data.difference].forEach(value => cell(row, format(value))); el("comparison-rows").appendChild(row); }
    el("comparison-status").textContent = "Calculated minus " + (reference ? "reference coefficient snapshot (omitted targets = zero)" : "canonical matrix at the same human inputs") +
      ": maximum absolute difference " + format(comparison.maximum) + "; RMS " + format(comparison.rms) + ".";
    el("matrix-status").textContent = (matrixEdited ? "Edited/imported wolf matrix" : "Canonical wolf matrix") + " \u00b7 " + matrix.rules.length + " ordered sparse edges \u00b7 " + matrix.id +
      ". Zero/near-zero edges are omitted; linear is the default. Targets are checked against the selected model before writes. Coefficient snapshots are diagnostics.";
    return result;
  }
  function renderTraits(traits) {
    const names = [...new Set([...matrix.rules.filter(rule => rule.function !== "constant" && core.sourceKind(rule.source) >= 2).map(rule => rule.source), ...Object.keys(traits)])].sort();
    const key = JSON.stringify(names);
    if (key !== traitNamesKey) {
      traitNamesKey = key; traitRows.length = 0; el("human-trait-controls").replaceChildren();
      for (const name of names) {
        const row = document.createElement("label"); row.className = "morph-row";
        const title = document.createElement("span"); title.textContent = name; row.appendChild(title);
        const available = document.createElement("input"); available.type = "checkbox"; available.setAttribute("aria-label", name + " has an explicit value");
        const number = document.createElement("input"); number.type = "number"; number.step = "any"; number.setAttribute("aria-label", name + " value");
        const origin = document.createElement("small");
        const change = () => { try {
          const next = humanTraits();
          if (available.checked) {
            if (!String(number.value).trim()) throw new Error("Enter a finite human trait value.");
            next[name] = Number(number.value);
          } else delete next[name];
          core.validateTraits(next); el("human-traits").value = JSON.stringify(next, null, 2); return edited();
        } catch (error) { try { renderTraits(humanTraits()); } catch (_) {} showError(error); } };
        available.addEventListener("change", change); number.addEventListener("change", change);
        row.appendChild(available); row.appendChild(number); row.appendChild(origin); el("human-trait-controls").appendChild(row);
        traitRows.push({ name, available, number, origin });
      }
    }
    for (const row of traitRows) {
      row.available.checked = Object.hasOwn(traits, row.name);
      row.number.value = format(row.available.checked ? traits[row.name] : window.CLAWMatrixKernel.sourceNeutral(core.sourceKind(row.name)));
      row.number.disabled = busy || !row.available.checked;
      row.origin.textContent = row.available.checked ? "Explicit preview value; verify imported provenance" : "Unavailable; checkbox declares a preview value";
    }
  }
  function refreshSliderValues(preserve = null) {
    let vector; try { vector = values(); } catch (_) { return; }
    for (const row of sliderRows) { const name = core.morphKey(vector, row.name), origin = core.morphKey(provenance, row.name);
      const value = name === undefined ? 0 : vector[name];
      row.range.min = String(Math.min(-1, value)); row.range.max = String(Math.max(2, value));
      row.range.value = String(value); if (row.number !== preserve) row.number.value = format(value);
      row.range.title = row.number.title = (origin === undefined ? null : provenance[origin]) || (name !== undefined ?
        "Provided preview coefficient; runtime value unmeasured" : "Unspecified preview zero; runtime value unmeasured"); }
  }
  function filterSliders() { const term = el("filter").value.toLowerCase(); for (const row of sliderRows) row.node.hidden = !row.name.toLowerCase().includes(term); }
  async function applyPair() {
    if (busy) return;
    if (!selectedPair()) { status("Open the selected human and wolf pair before applying values.", true); return; }
    const revision = ++inputRevision; matrixPending = true; buttons();
    try { calculate(); const result = await controller.apply(values(), matrix, actorWeight(), humanTraits());
      if (revision === inputRevision) { matrixPending = false; status("Updated both models · " + Object.keys(result.humanValues).length + " human controls → " +
        Object.keys(result.wolfValues).length + " wolf outputs."); }
    } catch (error) { if (revision === inputRevision) showError(error); } buttons();
  }
  function edited(name, preserve = null) {
    if (busy) return;
    if (name) provenance[core.morphKey(provenance, name) || name] = "Manually edited preview coefficient; not a game observation";
    inputLabel = "Edited human preview vector"; ++inputRevision;
    try { calculate(); refreshSliderValues(preserve); if (selectedPair()) return applyPair(); } catch (error) { showError(error); }
  }
  function buildSliders() {
    el("shared-sliders").replaceChildren(); sliderRows.length = 0;
    const pair = controller && controller.pair;
    el("human-control-status").textContent = !pair ? "Open a comparison pair to inspect its human body controls." :
      pair.human.names.some(name => core.sourceKind(name) === 0) ? "Body TRI controls affect the human model and its mapped wolf outputs." :
      "This human model has no body TRI controls. Set actor weight above; optional face/stature values are in Advanced human inputs. The selected human NIF keeps its fixed geometry.";
    if (!pair) return;
    for (const name of pair.human.names.filter(name => core.sourceKind(name) === 0)) {
      const row = document.createElement("label"); row.className = "morph-row";
      const title = document.createElement("span"); title.textContent = name; row.appendChild(title);
      const range = document.createElement("input"); range.type = "range"; range.step = ".01";
      const number = document.createElement("input"); number.type = "number"; number.step = "any";
      const origin = document.createElement("small");
      const change = control => { try { if (!String(control.value).trim()) throw new Error("Enter a finite human morph value.");
        const vector = values(), suppliedName = core.morphKey(vector, name) || name;
        vector[suppliedName] = Number(control.value); core.validateHuman(vector);
        if (busy) return;
        el("human").value = JSON.stringify(vector, null, 2); return edited(suppliedName, control);
      } catch (error) { showError(error); } };
      range.setAttribute("aria-label", name + " slider"); number.setAttribute("aria-label", name + " value");
      range.addEventListener("input", () => change(range)); number.addEventListener("input", () => change(number));
      number.addEventListener("change", () => change(number));
      row.appendChild(range); row.appendChild(number); el("shared-sliders").appendChild(row);
      sliderRows.push({ name, node: row, range, number, origin });
    }
    refreshSliderValues(); filterSliders();
    el("human-names").replaceChildren();
    for (const name of [...new Set([...pair.human.names.filter(name => core.sourceKind(name) === 0), "$actor.weight", ...traitRows.map(row => row.name)])]) { const option = document.createElement("option"); option.value = name; el("human-names").appendChild(option); }
  }
  function pairChanged(event) {
    const pair = controller && controller.pair;
    el("pair-status").textContent = pair ? (selectedPair() ? "Pair ready — Human: " : "Previous pair inactive for the selected files — Human: ") + pair.human.name + " \u00b7 Wolf: " + pair.wolf.name +
      ". Fixed selected NIFs: neutral geometry weight is not interpolated." : "No comparison pair is open.";
    const zoom = controller && controller.zoomStatus;
    el("zoom-status").textContent = !pair ? "Open a pair to synchronize rotation and zoom." :
      zoom && zoom.active ? "Rotation and zoom follow either model. Pan and framing stay independent." :
      zoom && zoom.error ? "Zoom link paused: " + zoom.error.message + " Reopen the pair to retry; rotation still follows." :
      "Rotation follows both models. Zoom link unavailable: this host lacks scoped view get/set support.";
    if (event && event.error) showError(event.error);
    if (event && geometry && !event.method.startsWith("zoom.")) { geometry = null; renderGravity(); el("geometry-rows").replaceChildren();
      el("geometry-status").textContent = "Vertex snapshot invalidated by a preview change. Read again for current vertices.";
      el("geometry-shape").disabled = true; el("geometry-page").disabled = true; }
    const bindingKey = pair ? pair.human.preview + ":" + pair.wolf.preview : null;
    if (bindingKey !== sliderPairKey) { sliderPairKey = bindingKey; buildSliders(); buildMatrix(); }
    buttons();
  }
  async function refreshModels() {
    const response = await controller.listModels();
    const root = response.root || null, rootChanged = modelRoot !== undefined && root !== modelRoot; modelRoot = root;
    el("catalog-root").textContent = "Morphbench model folder: " + (response.root || "not selected") +
      " · " + response.entries.length + " available model(s).";
    for (const id of ["human-model", "wolf-model"]) {
      const select = el(id), previous = select.value; select.replaceChildren();
      const empty = document.createElement("option"); empty.value = ""; empty.textContent = "Select the exact catalog resource\u2026"; select.appendChild(empty);
      for (const row of response.entries) { const option = document.createElement("option"); option.value = row.name; option.textContent = row.name; select.appendChild(option); }
      select.value = response.entries.some(row => row.name === previous) ? previous : "";
    }
    await reconcileSelectedPair(rootChanged);
    pairChanged();
    buttons(); return response.entries.length;
  }
  async function reconcileSelectedPair(rootChanged = false) {
    if (!controller || !controller.pair || !rootChanged && selectedPair()) return;
    ++inputRevision; matrixPending = true;
    // close() revokes authority immediately, then serializes disposal behind
    // any already sent write. An unsent wolf write cannot outlive selection.
    const closing = controller.close(); pairChanged(); await closing;
  }
  async function sidebarSelected(selection) {
    // The explicitly declared family stays authoritative. The controller stages
    // and validates this side before replacing it or applying retained inputs.
    if (!selection || selection.root !== modelRoot || typeof selection.name !== "string") return;
    const role = el("sidebar-role").value;
    if (!["human", "wolf"].includes(role)) return;
    if (busy) { status("Wait for the current preview operation, then select the model again."); return; }
    const select = el(role + "-model");
    if (![...select.children].some(option => option.value === selection.name)) {
      status("The selected model is not in this catalogue. Refresh catalog before choosing it.", true); return;
    }
    const pair = selectedPair();
    if (pair && pair[role].name === selection.name) {
      status("This model is already open on the " + role + " side. The comparison is unchanged."); return;
    }
    ++inputRevision; matrixPending = true;
    if (!pair) {
      select.value = selection.name; buttons();
      status("Selected " + role + " resource. Review the human family and both models, then Open comparison pair."); return;
    }
    let replaced = false;
    busy = true; buttons(); status("Replacing the " + role + " model; keeping the other preview and matrix\u2026");
    try {
      await controller.replace(role, selection.name, matrix, { humanValues: values(), actorWeight: actorWeight(), humanTraits: humanTraits() });
      replaced = true;
      select.value = selection.name;
      const cleanup = controller.failedCleanup.length > 0;
      status("Replaced the " + role + " model. The other preview, matrix and inputs are retained." +
        (cleanup ? " Cleanup of the old preview is incomplete; Close comparison pair retries it." : ""), cleanup);
    } catch (error) { showError(error); }
    finally { busy = false; pairChanged(); }
    if (replaced && selectedPair()) return applyPair();
  }
  async function profileChanged({ apply = true } = {}) {
    let changed = false;
    busy = true; buttons();
    try { if (controller && controller.pair) await controller.changeProfile(el("profile").value);
      resetMatrix(); reference = null; calculate(); status("Family changed. Review the declared family in Model settings.");
      changed = true;
      return true;
    } catch (error) {
      if (error.code === "reopenRequired") { try { await controller.close(); resetMatrix(); reference = null; calculate(); status("Resource sex changed. Select matching human and wolf resources and reopen the pair."); return true; }
        catch (cleanupError) { showError(cleanupError); } }
      else { if (controller && controller.pair) el("profile").value = controller.pair.profileId; showError(error); }
      return false;
    } finally { busy = false; pairChanged(); if (apply && changed && selectedPair()) await applyPair(); }
  }
  function resetMatrix() {
    matrix = checkedMatrix(core.getProfile(catalog, el("profile").value)); matrixEdited = false; matrixPending = true;
    if (matrix.sex === "female") el("game-female-family").value = matrix.family;
    else el("game-male-family").value = matrix.family;
    buildMatrix();
  }
  function checkedMatrix(candidate) {
    const normalized = core.validateMatrix(candidate), pair = controller && controller.pair;
    if (pair) {
      core.validateModel(pair.wolf.scene, { names: pair.wolf.names }, core.matrixTargets(normalized));
      // Canonical profiles deliberately tolerate unavailable capture sources.
      // New custom source names must belong to this human model; typo edits
      // must not silently replace a working rule with an always-zero input.
      const known = new Set([...(matrix ? matrix.rules.map(rule => rule.source) : []),
        ...core.getProfile(catalog, el("profile").value).rules.map(rule => rule.source), ...pair.human.names].map(core.providerIdentity));
      for (const rule of normalized.rules) if (rule.function !== "constant" && core.sourceKind(rule.source) === 0 && !known.has(core.providerIdentity(rule.source))) {
        throw new Error("Human model has no morph named " + rule.source + ". The working matrix is unchanged.");
      }
    }
    return normalized;
  }
  function matrixChange(change, { rebuild = true, control = null } = {}) {
    if (busy) return;
    try {
      const candidate = JSON.parse(JSON.stringify(matrix)); change(candidate);
      checkedMatrix(candidate);
      const recovering = matrixInvalid; matrixInvalid = false;
      if (control) control.setAttribute("aria-invalid", "false");
      if (JSON.stringify(candidate) === JSON.stringify(matrix)) {
        if (recovering && selectedPair()) return applyPair();
        return;
      }
      // Keep zero-gain rows editable while typing 0.5. The shared evaluator and
      // exporters still normalize/prune them according to the existing contract.
      matrix = candidate; matrixEdited = true; matrixPending = true; ++inputRevision;
      calculate();
      if (rebuild) buildMatrix();
      else Array.from(el("matrix-rows").children).forEach((row, index) => {
        const cap = row.children[5].children[0];
        if (cap !== control) cap.value = String(matrix.rules[index].cap);
      });
      if (selectedPair()) return applyPair();
      status("Matrix ready. Open a matching pair to preview it.");
    } catch (error) { ++inputRevision; matrixInvalid = true; if (control) control.setAttribute("aria-invalid", "true"); showError(error); } finally { buttons(); }
  }
  function filterMatrix() {
    const term = el("matrix-filter").value.toLowerCase();
    Array.from(el("matrix-rows").children).forEach((row, index) => {
      const rule = matrix.rules[index]; row.hidden = !(rule.source + " " + rule.target + " " + rule.function).toLowerCase().includes(term);
    });
  }
  function buildMatrix() {
    el("matrix-rows").replaceChildren(); matrixControls.length = 0; if (!matrix) return;
    const targets = availableTargets(matrix);
    const addControl = (row, node) => { const td = document.createElement("td"); td.appendChild(node); row.appendChild(td);
      if (["input", "select"].includes(node.tagName.toLowerCase())) matrixControls.push({ node, locked: Boolean(node.disabled) }); return node; };
    matrix.rules.forEach((rule, index) => {
      const row = document.createElement("tr"); cell(row, String(index + 1));
      const source = document.createElement("input"); source.type = "text"; source.value = rule.source;
      source.setAttribute("list", "human-names"); source.setAttribute("aria-label", "Human source edge " + (index + 1)); source.disabled = rule.function === "constant";
      source.addEventListener("change", () => matrixChange(candidate => { candidate.rules[index].source = source.value; })); addControl(row, source);
      const target = document.createElement("select"); target.setAttribute("aria-label", "Wolf target edge " + (index + 1));
      for (const name of [rule.target, ...targets.filter(name => core.providerIdentity(name) !== core.providerIdentity(rule.target))]) {
        const option = document.createElement("option"); option.value = name; option.textContent = name; target.appendChild(option);
      }
      target.value = rule.target; target.addEventListener("change", () => matrixChange(candidate => {
        const existing = candidate.rules.find(edge => core.providerIdentity(edge.target) === core.providerIdentity(target.value)); candidate.rules[index].target = target.value;
        if (existing) candidate.rules[index].cap = existing.cap;
      })); addControl(row, target);
      const fn = document.createElement("select"); fn.setAttribute("aria-label", "Function edge " + (index + 1));
      for (const name of ["linear", "positive", "negative", "smoothstep", "power", "constant"]) {
        const option = document.createElement("option"); option.value = name; option.textContent = name; fn.appendChild(option);
      }
      fn.value = rule.function; fn.addEventListener("change", () => matrixChange(candidate => {
        const edge = candidate.rules[index]; edge.function = fn.value; delete edge.exponent; delete edge.value;
        if (fn.value === "constant") { edge.source = ""; edge.value = 1; }
        else if (!edge.source) edge.source = (controller && controller.pair && controller.pair.human.names[0]) || (["Vanilla", "UNP"].includes(candidate.family) ? "$actor.weight" : "BodyMass");
        if (fn.value === "power") edge.exponent = 2;
      })); addControl(row, fn);
      for (const field of ["gain", "cap"]) {
        const control = document.createElement("input"); control.type = "number"; control.step = "any"; control.value = String(rule[field]);
        control.setAttribute("aria-label", field + " edge " + (index + 1));
        if (field === "cap") { control.min = "0"; control.max = "1"; }
        const change = () => matrixChange(candidate => {
          if (!control.value.trim()) throw new Error("Enter a finite " + field + ".");
          if (field === "cap") candidate.rules.filter(edge => core.providerIdentity(edge.target) === core.providerIdentity(rule.target)).forEach(edge => { edge.cap = Number(control.value); });
          else candidate.rules[index][field] = Number(control.value);
        }, { rebuild: false, control });
        control.addEventListener("input", change); control.addEventListener("change", change); addControl(row, control);
      }
      const parameter = document.createElement("input"); parameter.type = "number";
      parameter.setAttribute("aria-label", "Function parameter edge " + (index + 1));
      parameter.disabled = !["power", "constant"].includes(rule.function); parameter.step = rule.function === "power" ? "1" : "any";
      parameter.value = rule.function === "power" ? String(rule.exponent) : rule.function === "constant" ? String(rule.value) : "";
      if (rule.function === "power") { parameter.min = "1"; parameter.max = "8"; }
      const changeParameter = () => matrixChange(candidate => {
        if (!parameter.value.trim()) throw new Error("Enter a finite function parameter.");
        candidate.rules[index][rule.function === "power" ? "exponent" : "value"] = Number(parameter.value);
      }, { rebuild: false, control: parameter });
      parameter.addEventListener("input", changeParameter); parameter.addEventListener("change", changeParameter); addControl(row, parameter);
      const actions = document.createElement("div"); actions.className = "order-controls";
      for (const [label, offset] of [["\u2191", -1], ["\u2193", 1], ["\u00d7", 0]]) {
        const button = document.createElement("button"); button.type = "button"; button.textContent = label;
        button.setAttribute("aria-label", (offset ? "Move edge " + (offset < 0 ? "up" : "down") : "Remove edge") + " " + (index + 1));
        button.disabled = offset ? index + offset < 0 || index + offset >= matrix.rules.length : false;
        button.addEventListener("click", () => matrixChange(candidate => {
          if (!offset) candidate.rules.splice(index, 1);
          else [candidate.rules[index], candidate.rules[index + offset]] = [candidate.rules[index + offset], candidate.rules[index]];
        })); matrixControls.push({ node: button, locked: button.disabled }); actions.appendChild(button);
      }
      addControl(row, actions);
      const labels = ["Edge", "Human source", "Wolf target", "Function", "Gain", "Target cap", "Exponent / constant", "Order / remove"];
      Array.from(row.children).forEach((td, column) => td.setAttribute("data-label", labels[column]));
      el("matrix-rows").appendChild(row);
    }); filterMatrix(); buttons();
  }
  function availableTargets(current) {
    const pair = controller && controller.pair;
    const targets = new Map();
    for (const name of [...(pair ? pair.wolf.names : []), ...current.rules.map(rule => rule.target),
      ...core.getProfile(catalog, el("profile").value).rules.map(rule => rule.target)]) {
      const identity = core.providerIdentity(name); if (!targets.has(identity)) targets.set(identity, name);
    }
    return [...targets.values()];
  }
  function addEdge(constant) {
    matrixChange(candidate => {
      const pair = controller && controller.pair;
      if (candidate.rules.length >= window.CLAWMatrixKernel.maxRules) throw new Error("A matrix supports at most " + window.CLAWMatrixKernel.maxRules + " raw edges.");
      const sourceOptions = new Map();
      for (const name of [...candidate.rules.map(rule => rule.source).filter(Boolean), ...(pair ? pair.human.names : []), ...Object.keys(values()), "$actor.weight"]) {
        const identity = core.providerIdentity(name); if (!sourceOptions.has(identity)) sourceOptions.set(identity, name);
      }
      const sources = constant ? [""] : [...sourceOptions.values()];
      const activeSources = new Set(candidate.rules.map(rule => rule.source).filter(Boolean).map(core.providerIdentity));
      const activeTargets = new Set(candidate.rules.map(rule => core.providerIdentity(rule.target)));
      for (const target of availableTargets(candidate)) {
        if (activeSources.has(core.providerIdentity(target))) continue;
        for (const source of sources) {
          if (source && (core.providerIdentity(source) === core.providerIdentity(target) || activeTargets.has(core.providerIdentity(source)))) continue;
          if (candidate.rules.some(edge => core.providerIdentity(edge.source) === core.providerIdentity(source) && core.providerIdentity(edge.target) === core.providerIdentity(target))) continue;
          const existing = candidate.rules.find(edge => core.providerIdentity(edge.target) === core.providerIdentity(target));
          const edge = { source, target, gain: 1, cap: existing ? existing.cap : 1, function: constant ? "constant" : "linear" };
          if (constant) edge.value = 0; candidate.rules.push(edge); return;
        }
      }
      throw new Error("No unused source/target edge is available. Open a human model or remove an edge first.");
    });
  }
  function renderExportPage(page) {
    if (!exportSnapshot) return;
    const starts = exportSnapshot.pageStarts, count = starts.length;
    exportPage = Math.max(0, Math.min(count - 1, page));
    const start = starts[exportPage], end = starts[exportPage + 1] ?? exportSnapshot.text.length;
    el("export-text").value = exportSnapshot.text.slice(start, end);
    el("export-page").value = String(exportPage + 1); el("export-page").max = String(count);
    el("export-previous").disabled = exportPage === 0;
    el("export-next").disabled = exportPage === count - 1;
    el("export-page-status").textContent = "Page " + (exportPage + 1) + " of " + count +
      " \u00b7 complete export: " + exportSnapshot.bytes + " UTF-8 bytes. All pages remain available; the host download includes every page.";
  }
  function showExport(name, text, type = "application/json") {
    // Retain the immutable full text outside the DOM. Page boundaries keep UTF-8
    // characters intact, so saving pages in order reproduces the complete export.
    const pageStarts = [0]; let bytes = 0, pageBytes = 0;
    for (let offset = 0; offset < text.length;) {
      const point = text.codePointAt(offset), width = point > 0xffff ? 2 : 1;
      const size = point <= 0x7f ? 1 : point <= 0x7ff ? 2 : point <= 0xffff ? 3 : 4;
      if (pageBytes + size > exportPageBytes) { pageStarts.push(offset); pageBytes = 0; }
      pageBytes += size; bytes += size; offset += width;
    }
    exportSnapshot = Object.freeze({ name, type, text, bytes, pageStarts: Object.freeze(pageStarts) });
    el("export-title").textContent = "Export: " + name;
    renderExportPage(0); el("export-panel").hidden = false; el("export-panel").open = true; buttons();
    status("Prepared complete export: " + name + ". Use Prepare host download, or save every text page in order.");
  }
  async function exportChecked(run) { try { return await run(); } catch (error) { showError(error); } finally { buttons(); } }
  el("matrix-filter").addEventListener("input", filterMatrix);
  el("matrix-add").addEventListener("click", () => addEdge(false)); el("matrix-constant").addEventListener("click", () => addEdge(true));
  el("matrix-reset").addEventListener("click", () => exportChecked(() => {
    if (busy) return; resetMatrix(); ++inputRevision; calculate(); return selectedPair() ? applyPair() : undefined;
  }));
  el("matrix-export").addEventListener("click", () => exportChecked(async () => {
    showExport(matrix.id + ".wolf-matrix.json", input.matrixJSON(matrix));
    if (downloadSupported) {
      el("export-panel").open = false;
      await downloadExport();
    }
  }));
  el("matrix-xml").addEventListener("click", () => exportChecked(() => showExport("MorphLinks.xml", core.exportCatalog(catalog, matrix, el("game-female-family").value, el("game-male-family").value), "application/xml")));
  el("matrix-import").addEventListener("change", async () => {
    const file = el("matrix-import").files[0]; if (!file || busy) return; const revision = ++inputRevision;
    try { const text = await file.text(); if (revision !== inputRevision) return;
      matrix = checkedMatrix(input.parseMatrix(text, core.getProfile(catalog, el("profile").value))); matrixEdited = true; matrixPending = true;
      calculate(); buildMatrix(); status("Imported the complete matrix.");
      if (selectedPair()) await applyPair();
    } catch (error) { showError(error); } finally { el("matrix-import").value = ""; buttons(); }
  });
  el("matrix-import-toggle").addEventListener("click", () => {
    el("matrix-import-panel").open = !el("matrix-import-panel").open;
    if (el("matrix-import-panel").open) el("matrix-paste").focus();
  });
  el("matrix-paste-load").addEventListener("click", () => exportChecked(() => {
    if (busy) return; ++inputRevision;
    matrix = checkedMatrix(input.parseMatrix(el("matrix-paste").value, core.getProfile(catalog, el("profile").value))); matrixEdited = true; matrixPending = true;
    calculate(); buildMatrix(); status("Imported the complete matrix.");
    if (selectedPair()) return applyPair();
  }));
  el("snapshot-import").addEventListener("change", async () => {
    const file = el("snapshot-import").files[0]; if (!file) return; const revision = ++inputRevision;
    try { const text = await file.text(); if (revision !== inputRevision) return;
      reference = input.parseWolfSnapshot(text, matrix); calculate(); status("Loaded the diagnostic coefficient reference. No preview changed.");
    } catch (error) { showError(error); } finally { el("snapshot-import").value = ""; }
  });
  el("snapshot-clear").addEventListener("click", () => exportChecked(() => { reference = null; calculate(); }));
  el("snapshot-export").addEventListener("click", () => exportChecked(() => {
    const result = calculate(); showExport(matrix.id + ".wolf-coefficients.json", JSON.stringify({ schemaVersion: 1,
      kind: "claw-wolf-coefficient-snapshot", profileId: matrix.id, wolfValues: result.values, humanValues: values(), actorWeight: actorWeight(), humanTraits: humanTraits(), unavailableTraits: result.unavailableTraits,
      note: "Diagnostic coefficients only. Import/export the wolf matrix preset to preserve conversion functions." }, null, 2));
  }));
  el("export-select").addEventListener("click", () => { el("export-text").focus(); el("export-text").select(); });
  el("export-previous").addEventListener("click", () => renderExportPage(exportPage - 1));
  el("export-next").addEventListener("click", () => renderExportPage(exportPage + 1));
  el("export-go").addEventListener("click", () => exportChecked(() => {
    if (!exportSnapshot) return;
    const page = Number(el("export-page").value);
    if (!Number.isInteger(page) || page < 1 || page > exportSnapshot.pageStarts.length) {
      throw new Error("Choose an export page between 1 and " + exportSnapshot.pageStarts.length + ".");
    }
    renderExportPage(page - 1);
  }));
  async function downloadExport() {
    const snapshot = exportSnapshot;
    if (!snapshot) throw new Error("Prepare an export first.");
    const result = await sdk.request("exports.prepare", {filename:snapshot.name, format:snapshot.type === "application/xml" ? "xml" : "json", text:snapshot.text});
    if (!result || result.prepared !== true) throw new Error("The host did not acknowledge the prepared export.");
    status("Prepared " + result.filename + " in the Morphbench host. Click the host's Download button to save the exact snapshot.");
  }
  el("export-download").addEventListener("click", () => exportChecked(downloadExport));
  let gravity = null, gameReport = null, gameError = "";
  function renderGravity() {
    const label = el("gravity-status");
    label.className = "muted";
    if (geometry) delete geometry.gravity;
    if (gameError || (el("gravity-game").files.length && !gameReport)) {
      if (gameError) label.className = "error";
      label.textContent = gameError || "Reading game report…";
      return;
    }
    if (!gravity || !geometry) {
      label.textContent = (gameReport ? "Game report loaded. " : "")
        + (gravity ? "Read both previews to check this reference." : "Select a gravity reference.");
      return;
    }
    try {
      const result = window.CLAWGravity.compare(geometry.models.wolf, gravity, gameReport);
      geometry.gravity = result;
      label.textContent = "NIF matched · " + result.points + " sample points · max error " + result.maxError.toPrecision(3)
        + " GU · " + (result.fallback ? "static fallback without FSMP" : result.mode)
        + (result.effects?.length ? " · " + result.effects.join(" + ") : "")
        + (result.joints ? " · setup projections " + result.projected + "/" + result.joints : "")
        + (result.conditional ? " · " + result.conditional + " depend on skeleton attachment" : "")
        + (result.game ? " · Game " + result.game.run + " · " + result.game.channels
          + " morphs matched · CPU error " + result.game.maxError.toPrecision(3) + " GU" : "");
    } catch (error) { label.className = "error"; label.textContent = error.message; }
  }
  el("gravity-clear-game").addEventListener("click", () => {
    el("gravity-game").value = "";
    el("gravity-clear-game").disabled = true;
    gameReport = null;
    gameError = "";
    renderGravity();
  });
  async function loadGravity(event) {
    const field = event.target, file = field.files[0];
    const game = field.id === "gravity-game";
    if (game) { gameReport = null; gameError = ""; el("gravity-clear-game").disabled = !file; }
    else gravity = null;
    renderGravity();
    if (!file) return;
    try {
      if (file.size > 4 * 1024 * 1024) throw new Error("File exceeds 4 MiB.");
      const text = await file.text();
      if (file !== field.files[0]) return;
      const value = JSON.parse(text);
      if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Expected a JSON object.");
      if (game) gameReport = value;
      else gravity = value;
      renderGravity();
    } catch (error) {
      if (file === field.files[0]) {
        if (game) gameError = error.message;
        el("gravity-status").className = "error";
        el("gravity-status").textContent = error.message;
      }
    }
  }
  for (const id of ["gravity-file", "gravity-game"]) el(id).addEventListener("change", loadGravity);
  function geometryShapes() { return geometry ? ["human", "wolf"].flatMap(role => geometry.models[role].shapes.map(shape => ({ role, shape }))) : []; }
  function renderGeometry() {
    const entry = geometryShapes()[Number(el("geometry-shape").value)]; el("geometry-rows").replaceChildren(); if (!entry) return;
    const shape = entry.shape, pages = Math.max(1, Math.ceil(shape.vertexCount / 100));
    const page = Math.max(0, Math.min(pages - 1, Math.floor(Number(el("geometry-page").value) || 0)));
    el("geometry-page").value = String(page); el("geometry-page").max = String(pages - 1);
    const triple = (list, index) => list.slice(index, index + 3).map(format).join(", ");
    for (let vertex = page * 100; vertex < Math.min(shape.vertexCount, (page + 1) * 100); vertex++) {
      const row = document.createElement("tr"), index = vertex * 3; cell(row, String(vertex));
      [shape.baseVertices, shape.vertices, shape.deltas].forEach(list => cell(row, triple(list, index)));
      cell(row, format(Math.hypot(...shape.deltas.slice(index, index + 3)))); el("geometry-rows").appendChild(row);
    }
    el("geometry-status").textContent = entry.role + " / " + shape.name + ": " + shape.vertexCount + " vertices; max displacement " +
      format(shape.maximumDisplacement) + "; RMS " + format(shape.rmsDisplacement) + "; captured " + geometry.capturedAt + ". Page " + page + " of " + (pages - 1) + ".";
  }
  el("geometry-shape").addEventListener("change", () => { el("geometry-page").value = "0"; renderGeometry(); });
  el("geometry-page").addEventListener("change", renderGeometry);
  el("geometry-read").addEventListener("click", async () => {
    busy = true; buttons(); status("Reading every shape's current and initial vertex positions in both previews\u2026");
    geometry = null; renderGravity();
    try { geometry = await controller.readGeometry(); renderGravity(); el("geometry-shape").replaceChildren();
      geometryShapes().forEach((entry, index) => { const option = document.createElement("option"); option.value = String(index);
        option.textContent = entry.role + " / " + entry.shape.name + " (" + entry.shape.vertexCount + " vertices)"; el("geometry-shape").appendChild(option); });
      el("geometry-shape").disabled = false; el("geometry-page").disabled = false; el("geometry-page").value = "0"; renderGeometry();
      status("Read all current/rest vertices and calculated every vertex delta. Export retains the complete arrays.");
    } catch (error) { showError(error); } finally { busy = false; buttons(); }
  });
  el("geometry-export").addEventListener("click", () => exportChecked(() => { if (geometry) showExport(matrix.id + ".paired-vertices.json", JSON.stringify(geometry)); }));
  el("profile").addEventListener("change", () => { ++inputRevision; return profileChanged(); });
  el("human").addEventListener("input", () => { provenance = Object.create(null); return edited(); });
  el("human-traits").addEventListener("input", () => edited());
  el("actor-weight").addEventListener("change", () => {
    el("actor-weight-provenance").textContent = "Manually edited preview actor weight; not a measured game value. Fixed NIF neutral geometry remains unchanged.";
    return edited();
  });
  el("filter").addEventListener("input", filterSliders);
  for (const id of ["human-model", "wolf-model"]) el(id).addEventListener("change", async () => {
    ++inputRevision; matrixPending = true; busy = true; buttons();
    try { await reconcileSelectedPair(); status("Resource selection changed. Click Open comparison pair to activate these files before editing morphs."); }
    catch (error) { showError(error); } finally { busy = false; pairChanged(); }
  });
  el("refresh-models").addEventListener("click", async () => {
    busy = true; buttons();
    try { const count = await refreshModels(); status(selectedPair() ? "Catalog refreshed. The current comparison pair is ready." : count ?
      "Catalog refreshed. Select both resources and click Open comparison pair." : "No models found. Choose a resource folder in Morphbench, then Refresh catalog here."); }
    catch (error) { showError(error); } finally { busy = false; pairChanged(); }
  });
  el("open-pair").addEventListener("click", async () => {
    let opened = false;
    busy = true; buttons();
    status("Opening the selected human and wolf resources\u2026");
    try { await controller.open(el("profile").value, el("human-model").value, el("wolf-model").value, matrix);
      opened = true;
      matrixPending = true; el("resources").open = false;
      status("Pair ready. Move a human slider or edit the matrix to update both models.");
    } catch (error) { showError(error); } finally { busy = false; pairChanged(); }
    if (opened && selectedPair()) await applyPair();
  });
  el("close-pair").addEventListener("click", async () => {
    busy = true; buttons(); status("Closing this plugin's comparison previews\u2026"); try { await controller.close(); status("Closed this plugin's comparison previews."); }
    catch (error) { showError(error); } finally { busy = false; pairChanged(); }
  });
  function loadPreset() {
    const preset = presets[Number(el("preset").value)]; if (!preset) return;
    ++inputRevision;
    const vector = input.effective(preset, Number(el("weight").value));
    provenance = Object.fromEntries(Object.keys(vector).map(name => [name, "Preset endpoint interpolation; not runtime-observed"]));
    inputLabel = "Preset " + preset.name + " at coefficient weight " + el("weight").value + "; selected NIF geometry stays fixed";
    el("human").value = JSON.stringify(vector, null, 2); calculate(); buildSliders();
    status("Loaded human preset coefficients.");
    if (selectedPair()) return applyPair();
  }
  el("human-reset").addEventListener("click", () => exportChecked(() => {
    if (busy) return;
    ++inputRevision;
    el("human").value = "{}"; provenance = Object.create(null);
    inputLabel = "Reset human preview coefficients"; presets = [];
    el("preset-controls").hidden = true;
    calculate(); refreshSliderValues();
    status("Human morph values reset. Move the current body's sliders to shape both models.");
    if (selectedPair()) return applyPair();
  }));
  for (const id of ["preset", "weight"]) el(id).addEventListener("change", () => {
    try { return loadPreset(); } catch (error) { showError(error); } });
  el("import").addEventListener("change", async () => {
    const file = el("import").files[0]; if (!file) return; const importRevision = ++inputRevision;
    try { const text = await file.text();
      if (importRevision !== inputRevision) return;
      if (file.name && file.name.toLowerCase().endsWith(".xml")) {
        presets = input.parseXML(text); el("preset").replaceChildren();
        presets.forEach((preset, index) => { const option = document.createElement("option"); option.value = String(index);
          option.textContent = preset.name + " \u00b7 " + preset.set; el("preset").appendChild(option); });
        el("preset-controls").hidden = false; await loadPreset();
      } else {
        const parsed = input.parseJSON(text);
        if (parsed.profileId) { core.getProfile(catalog, parsed.profileId); if (parsed.profileId !== el("profile").value) {
          el("profile").value = parsed.profileId; if (!await profileChanged({ apply: false })) return; } }
        if (importRevision !== inputRevision) return;
        el("human-traits").value = JSON.stringify(parsed.humanTraits || {}, null, 2);
        provenance = parsed.provenance; inputLabel = parsed.label; el("human").value = JSON.stringify(parsed.values, null, 2);
        if (parsed.actorWeight !== undefined) {
          el("actor-weight").value = String(parsed.actorWeight);
          el("actor-weight-provenance").textContent = "Imported explicit normalized actor weight. Import is not proof of a measured game value; fixed NIF geometry remains unchanged.";
        }
        presets = []; el("preset-controls").hidden = true; calculate(); buildSliders();
        status("Imported human values.");
        if (selectedPair()) await applyPair();
      }
    } catch (error) { showError(error); } finally { el("import").value = ""; }
  });
  try {
    for (const profile of catalog.profiles) { const option = document.createElement("option"); option.value = profile.id;
      option.textContent = profile.family + " " + profile.version + (profile.family === "BHUNP" ? " Advanced Ver4" : profile.family === "UNP" ? " Renewal (classic, weight and traits)" : "") + " (" + profile.sex + ")"; el("profile").appendChild(option); }
    resetMatrix(); el("provenance").textContent = "Mapping XML SHA-256: " + catalog.source.sha256; calculate(); buttons();
    sdk.connect().then(async info => {
      controller = new window.CLAWPreview.PreviewController(sdk, catalog, { onState: pairChanged }); supported = controller.supports(info);
      geometrySupported = info.capabilities.includes("previews.geometry");
      downloadSupported = info.capabilities.includes("exports.prepare");
      el("geometry-support").textContent = geometrySupported ? "Public scoped geometry is available. Reads use only this plugin's two previews." :
        "Unavailable: this host does not advertise previews.geometry {preview, shape}. Current/base vertex reads require that public host capability.";
      if (!supported) { el("paired-support").textContent = "This host lacks independent previews. Published Application 0.8.0 supports calculation only here; paired panels need the qualified previews.* extension.";
        status("Paired preview unavailable. Calculation and input import remain available."); buttons(); return; }
      el("paired-support").textContent = "Independent previews available. Select both resources explicitly; rotation and optional scoped zoom are linked when the pair opens.";
      const count = await refreshModels();
      status(count ? "Select a human family and both model files, then click Open comparison pair." :
        "No models found. Choose your resource folder in Morphbench's main browser/launcher, then Refresh catalog here."); buttons();
      if (info.capabilities.includes("models.selection.subscribe")) {
        sdk.on("models.selected", sidebarSelected);
        try {
          const subscription = await sdk.request("models.selection.subscribe", { enabled: true });
          if (!subscription || subscription.enabled !== true) throw new Error("The host did not enable sidebar model selection.");
          el("sidebar-role").value = "human"; el("sidebar-selection").hidden = false;
        } catch (error) { showError(error); }
      }
    }).catch(showError);
  } catch (error) { showError(error); }
})();
