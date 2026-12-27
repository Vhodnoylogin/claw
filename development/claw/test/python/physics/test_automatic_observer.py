"""Bridge failure-path regressions; engine/provider execution is separate."""
from pathlib import Path
import hashlib
import importlib.util
import json
import unittest
from runtime_source import UNITS, definition

ROOT = (Path(__file__).resolve().parents[3] / 'src/python/physics')
spec = importlib.util.spec_from_file_location('claw_auto_build', ROOT/'build.py')
build = importlib.util.module_from_spec(spec); spec.loader.exec_module(build)

def model():
    node = build.NODES[0]
    result = {'schemaVersion':3, 'frame':'node-local-game-units', 'domain':[0,1],
              'evaluator':'deform-actual-normalized-rest-LBS-support-then-PCA-refit-v1', 'morphs':['CLAWHeadEarSize'],
              'slots':[{'node':node, 'male':{'partitionIndices':[0,1]}, 'female':{'partitionIndices':[0,1]}}],
              'regions':{sex+'/'+node:{'points':[[0,0,0],[0,1,0]],'deltas':{}} for sex in ('male','female')}}
    canonical = json.dumps({k:result[k] for k in ('evaluator','morphs','regions','slots')}, sort_keys=True,separators=(',',':')).encode()
    result['modelIdentity'] = 'CLAW.Physics.CurrentVector.' + hashlib.sha256(canonical).hexdigest()
    return result

class AutomaticObserverTests(unittest.TestCase):
    def test_female_p1_slots_keep_indices_without_a_fabricated_male_capsule(self):
        fit = model(); node = build.BREAST_NODES[0]
        fit['slots'].append({'node':node,'sexMask':'female','male':None,'female':{'partitionIndices':[0,1]}})
        fit['regions']['female/'+node] = {'points':[[0,0,0],[0,1,0]],'deltas':{}}
        canonical = json.dumps({k:fit[k] for k in ('evaluator','morphs','regions','slots')},sort_keys=True,separators=(',',':')).encode()
        fit['modelIdentity'] = 'CLAW.Physics.CurrentVector.'+hashlib.sha256(canonical).hexdigest()
        build.validate_fitted_model(fit)
        self.assertEqual(build.expected_capsule_count_for_sex(fit,'male'),1)
        self.assertEqual(build.expected_capsule_count_for_sex(fit,'female'),2)
        data = build.render_data(json.loads((ROOT/'recipe.json').read_text()),json.loads((ROOT/'capsules.json').read_text()),fit)
        self.assertIn('If !female && (slot == 1)',data)
        self.assertIn('Return 1129054208 + slot',data)

    def test_current_vector_identity_pins_support_data_and_cannot_fall_back_to_affine(self):
        fit = model(); build.validate_fitted_model(fit)
        recipe = json.loads((ROOT/'recipe.json').read_text()); capsules = json.loads((ROOT/'capsules.json').read_text())
        data = build.render_data(recipe,capsules,fit)
        self.assertIn('Bool Function NativeFitRequired() Global\n  Return True',data)
        self.assertIn(fit['modelIdentity'],data)
        self.assertIn('Return None\nEndFunction',data)
        self.assertIn('Return -1.0\nEndFunction',data)
        fit['regions']['male/'+build.NODES[0]]['points'][0][0] = 1
        with self.assertRaisesRegex(ValueError,'identity differs'): build.validate_fitted_model(fit)

    def test_native_cleanup_keeps_identity_check_during_snapshot_invalidation(self):
        actor = (ROOT/'papyrus/CLAWPhysicsActor.psc').read_text()
        cleanup = actor.split('Bool Function CleanupContextCurrent',1)[1].split('EndFunction',1)[0]
        self.assertIn('_nativeOwner && !CLAWPhysicsNative.ActorCurrent(target)',cleanup)
        generation = actor.split('Function MarkModelGenerationChanged()',1)[1].split('EndFunction',1)[0]
        self.assertNotIn('_nativeOwner = False',generation)
        self.assertIn('_nativeSnapshot = False',generation)
        sync = actor.split('Int Function SynchronizeObservedMorphs(',1)[1].split('EndFunction',1)[0]
        self.assertIn('CLAWPhysicsData.NativeFitRequired() && !nativeSnapshot',sync)

    def test_native_observer_reads_provider_aggregate_and_never_papyrus_key_sum(self):
        observe = definition('PhysicsRuntime', 'void observePhysics(RE::Actor* actor, bool retryPose) {')
        read = definition('MorphRuntime', 'float effectiveMorph(')
        apply = definition('MorphRuntime', 'void applyObservedMorphs(')
        self.assertIn('effectiveMorph(actor, name.c_str())', observe)
        self.assertIn('morphs->GetBodyMorphs(skeeReference(actor), name)', read)
        self.assertIn('applyObservedMorphs(actor)', observe)
        self.assertLess(apply.index('invalidateSurfaceAudit'), apply.index('morphs->ApplyBodyMorphs(skeeReference(actor), false)'))
        self.assertNotIn('morphs->GetMorph(', observe + read)
        self.assertIn('binding.pointer != actor',observe)
        host = (ROOT/'papyrus/CLAWPhysicsHost.psc').read_text()
        self.assertIn('ElseIf outcome == 6',host)
        self.assertIn('AcknowledgePoseSnapshot(target, generation, token, acceptedMode == 2)',host)
        self.assertIn('ElseIf kind == "snapshot" && acceptedMode == 1\n        CLAWPhysicsNative.AcknowledgeSnapshot(target, generation, token)',host)
        self.assertIn('Function OnPhysicsCandidate(',host)
        self.assertIn('helper.GetTrackedActor() == None && helper.GetAcceptedLedgerCount() == 0',host)
        self.assertIn('physicsPopulationBlocked', UNITS['PhysicsRuntime'])
        self.assertNotIn('SetWeight(', ''.join(UNITS.values()))
        self.assertIn('binding.observation.publishedWeight != job.weight', UNITS['PhysicsRuntime'])

    def test_pose_retry_is_separate_from_capture_and_rechecks_observation(self):
        scan = definition('PhysicsRuntime', 'void queuePhysicsPoseScan() {')
        self.assertIn('visitOne(deliveryCursor, true);', scan)
        self.assertIn('visitOne(captureCursor, false);', scan)
        self.assertIn('retry ? binding.delivered || binding.poseOffer.claimed : !binding.delivered', scan)
        self.assertIn('if (retry) observePhysics(actor.get(), true);', scan)
        self.assertIn('(retryPose || !binding.poseBaseSnapshot)', UNITS['PhysicsRuntime'])

    def test_expired_pose_fit_does_not_replace_acknowledged_capsules(self):
        result = definition('PhysicsRuntime', 'std::jthread startPhysicsWorker() {')
        expires = result.index('if (currentWorld().vr && (!job.pose ||\n                    !claw::physics::VRPoseCaptureCurrent')
        self.assertLess(result.index('binding.fitPending = false;'), expires)
        self.assertLess(expires, result.index('binding.needsFit = false;'))
        self.assertLess(expires, result.index('binding.offeredCapsules = std::move(offered);'))
        self.assertNotIn('binding.capsules[slot] =', result)
        self.assertLess(expires, result.index('publishPhysics(actor, binding, job.poseBaseSnapshot'))

    def test_pose_claim_gates_provider_attempts_and_keeps_last_accepted_baseline(self):
        host = (ROOT/'papyrus/CLAWPhysicsHost.psc').read_text().split('Function ProcessAutomatic(', 1)[1]
        self.assertLess(host.index('ClaimSnapshot('), host.index('GetValues('))
        self.assertLess(host.index('ClaimSnapshot('), host.index('helper.SynchronizePose('))
        self.assertLess(host.index('AcknowledgePoseSnapshot('), host.index('CancelSnapshot('))
        discard = definition('PhysicsRuntime', 'void discardPhysicsPoseOffer(')
        self.assertIn('keepPredecessor ? binding.poseBaseSnapshot : 0', discard)
        self.assertIn('binding.offeredCapsules.clear()', discard)
        self.assertNotIn('binding.capsules', discard)
        ack = definition('PhysicsRuntime', 'void acknowledgePhysicsSnapshot(')
        self.assertLess(ack.index('poseDelta.has_value() != (binding.poseBaseSnapshot != 0)'),
                        ack.index('binding.capsules = std::move(binding.offeredCapsules)'))

    def test_force_event_retires_claimed_offer_before_main_task_observation(self):
        event = definition('Lifecycle', 'void queueActor(')
        self.assertLess(event.index('std::lock_guard lock(actors().mutex)'), event.index('if (force) invalidatePhysics(id)'))
        self.assertLess(event.index('if (force) invalidatePhysics(id)'), event.index('tasks->AddTask'))
        self.assertLess(event.index('tasks->AddTask'), event.index('observePhysics('))
        task = event.split('tasks->AddTask', 1)[1]
        self.assertLess(task.index('std::lock_guard lock(actors().mutex)'), task.index('token != session.epoch'))
        invalidation = definition('PhysicsRuntime', 'void invalidatePhysics(')
        self.assertIn('binding.ready = false', invalidation)  # The token read, claim and ACK all require ready.
        self.assertIn('if (binding.poseOffer.captured) discardPhysicsPoseOffer(binding, false)', invalidation)
        self.assertNotIn('physicsAuthority', invalidation)  # Preserve existing cleanup authority.
        events = definition('Lifecycle', 'class Events')
        for event, force in (('TESObjectLoaded', True), ('TESSwitchRaceComplete', True), ('NiNodeUpdate', False)):
            callback = events.split(f'::{event}Event* event', 1)[1].split('kContinue', 1)[0]
            self.assertIn('queueActor(', callback)
            self.assertEqual(', true);' in callback, force)

    def test_pose_trace_is_staged_before_dispatched_and_consumed_at_first_current_ack(self):
        publish = definition('PhysicsRuntime', 'void publishPhysics(')
        self.assertLess(publish.index('binding.snapshot = nextPhysicsSnapshot++'), publish.index('binding.poseReceipt.emplace'))
        self.assertLess(publish.index('binding.poseReceipt.emplace'), publish.index('signalPhysicsSnapshot'))
        ack = definition('PhysicsRuntime', 'void acknowledgePhysicsSnapshot(')
        self.assertLess(ack.index('if (!physicsSnapshot('), ack.index('if (binding.delivered'))
        self.assertLess(ack.index('if (binding.delivered'), ack.index('std::exchange(binding.poseReceipt'))
        self.assertIn('poseDelta.has_value() || !binding.poseBaseSnapshot', ack)

    def test_manual_intent_blocks_offer_and_claim_then_task_repeats_revocation(self):
        offer = definition('MorphRuntime', 'void offerSourceBootstrap(RE::Actor* actor) {')
        self.assertIn('if (pendingActorRequest(actor)) return;',offer)
        cached = definition('MorphRuntime', 'State* sourceCandidateCached(')
        self.assertIn('sourcePolicyAllows(state, actor)',cached)
        body = definition('Papyrus', 'struct BodyRequest {')
        bind, apply = body.split('std::string apply(',1)
        self.assertIn('operation != Operation::refresh',bind)
        self.assertIn('revokeSourceBootstrap(state)',bind)
        self.assertIn('state.adoptedDefault = false',bind)
        self.assertLess(apply.index('stateFor(target, true, nullptr)'), apply.index('bind(*state, ticket)'))
        self.assertLess(apply.index('bind(*state, ticket)'), apply.index('if (operation == Operation::assign)'))
        queued = definition('Papyrus', 'bool queueRequest(')
        self.assertIn('bind(state, ticket);', bind.split('void admit(', 1)[1])
        self.assertLess(queued.index('change.admit(*state, *ticket)'), queued.index('tasks->AddTask'))
        task = queued.split('tasks->AddTask', 1)[1]
        self.assertLess(task.index('!channel.owns(id, ticket)) return;'), task.index('change.apply(target, ticket)'))
        owns = definition('ActorRuntime', 'bool ActorRequestChannel::owns(')
        self.assertIn('return ledger.owns(id, ticket, currentWorld().epoch.load());', owns)
        saved = definition('Serialization', 'void ActorRuntime::save(SKSE::SerializationInterface*')
        self.assertNotIn('sourceToken',saved)
        self.assertNotIn('adoptedDefault',saved)

    def test_cached_status_rechecks_world_after_request_lookup(self):
        status = definition('Papyrus', 'BodyStatus bodyStatus(')
        self.assertEqual(status.count('boundState(actor)'), 1)
        self.assertLess(status.index('bodyRequests.find(actor, state)'), status.index('if (!currentWorld().enabled || !state)'))
        self.assertLess(status.index('if (!currentWorld().enabled || !state)'), status.index('return {state->status'))
        for name in ('std::int32_t getStatus', 'RE::BSFixedString lastError'):
            callback = definition('Papyrus', f'{name}(RE::StaticFunctionTag*')
            self.assertLess(callback.index('std::lock_guard lock(actors().mutex)'), callback.index('bodyStatus(actor)'))

    def test_source_bootstrap_requires_actual_public_readiness_and_internal_generation(self):
        ready = definition('MorphRuntime', 'bool sourceProviderReady()')
        self.assertIn('obodyApiReady.load()',ready)
        self.assertIn('obodyStockGenerationEpoch.load() == obodyProviderEpoch.load()',ready)
        self.assertIn('payload.responsiblePluginInterface == nullptr', UNITS['MorphRuntime'])
        self.assertIn('request.readinessEventListener = &obodyReadiness', UNITS['MorphRuntime'])
        self.assertIn('morphs->HasBodyMorphName', UNITS['MorphRuntime'])
        self.assertNotIn('SetDistributionKey(', ''.join(UNITS.values()))

if __name__ == '__main__': unittest.main()
