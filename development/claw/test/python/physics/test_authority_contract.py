"""Actual Host/native authority wiring contracts; no game/provider simulation."""
from pathlib import Path
import re
import unittest
from runtime_source import UNITS, definition

ROOT = Path(__file__).resolve().parents[3]
HOST = (ROOT / "src/python/physics/papyrus/CLAWPhysicsHost.psc").read_text()
CONTROL = (ROOT / "src/python/physics/papyrus/CLAWPhysicsControl.psc").read_text()
PHYSICS = UNITS["PhysicsRuntime"]

def body(source, name):
    return re.search(r"(?im)^.*?Function " + name + r"\([^\n]*\)[^\n]*\n(.*?)^EndFunction", source, re.S | re.M).group(1)

class PhysicsAuthorityContracts(unittest.TestCase):
    def test_only_explicit_enable_selects_qualified_and_population_selects_initial(self):
        explicit = body(HOST, "EnableAutomatic")
        candidate = body(HOST, "OnPhysicsCandidate")
        cached = body(HOST, "ProcessAutomatic")
        self.assertIn("expectedRuntime, False)", explicit)
        self.assertIn("expectedRuntime, True)", candidate)
        self.assertNotIn("RegisterQualifiedActor", cached + candidate)
        self.assertNotIn("EnableAutomaticInternal", cached)
        dispatch = body(HOST, "RegisterAutomatic")
        self.assertLess(dispatch.index("If initialPopulation"), dispatch.index("ElseIf qualified"))
        for api in ("RegisterInitialActor", "RegisterQualifiedActor", "RegisterActor"):
            self.assertRegex(dispatch, api + r"\([^\n]+expectedRuntime\)")
    def test_new_grant_requires_retired_old_ledger_before_requalification(self):
        enable = body(HOST, "EnableAutomaticInternal")
        ledger = enable.index('Return Fail(-5, "Retire the exact previous capsule ledger')
        self.assertLess(ledger, enable.index("helper.QualifyForActor"))
        self.assertLess(ledger, enable.index("RegisterAutomatic"))
        self.assertNotIn("AcknowledgeProviderReset", enable)
    def test_cached_events_are_current_wakeups_and_old_snapshot_cannot_clean_new(self):
        cached = body(HOST, "ProcessAutomatic")
        self.assertLess(cached.index("ConditionCurrent(target, kind, expectedRuntime)"), cached.index("helper.MarkModelGenerationChanged"))
        stale = cached[cached.index('If !CLAWPhysicsNative.ClaimSnapshot'):cached.index('Float[] values')]
        self.assertIn('kind == "snapshot" && CLAWPhysicsNative.ConditionCurrent(target, "renew", expectedRuntime) && helper.CleanupGeneration(generation)', stale)
        self.assertNotIn('kind == "pose"', stale)
        condition = definition("PhysicsRuntime", "bool physicsConditionCurrent(")
        # Papyrus can intern "ready" as "Ready". Keep the lifecycle name
        # as a BSFixedString while matching session identity exactly.
        self.assertIn("physicsSessionMatches(expectedSession.c_str())", condition)
        self.assertIn('if (condition == "renew" || condition == "ready") return binding.condition == "waiting" && authority.renewable(owner)',
                      " ".join(condition.split()))
        self.assertIn("if (!binding.active || authority.pending()) return false", condition)
        self.assertIn("boundPhysics(*actor)", condition)
    def test_native_registration_ticket_is_captured_before_task_and_rechecked(self):
        register = definition("PhysicsRuntime", "bool registerPhysics(")
        self.assertLess(register.index("physicsAuthority.admit"), register.index("tasks->AddTask"))
        self.assertLess(register.index("old->second.ready = false"), register.index("tasks->AddTask"))
        self.assertIn("observePhysicsContext(target, state)", register)
        self.assertIn("physicsAuthority.commit(ticket, physicsOwner(state), pending->second)", register)
        self.assertGreaterEqual(register.count("physicsSessionMatches("), 2)
        unregister = definition("PhysicsRuntime", "void physicsUnregister(")
        self.assertIn("physicsAuthority.suspend()", unregister)
        self.assertNotIn("states.erase", unregister)
        self.assertIn("state.physicsAuthority.engaged()) continue", PHYSICS)
    def test_process_world_and_same_world_session_proof_are_fixed_at_first_boundary(self):
        begin = body(CONTROL, "BeginSession")
        self.assertLess(begin.index("BeginSessionToken()"), begin.index("GetHost()"))
        self.assertIn("NotifySessionChanged(expectedRuntime)", begin)
        self.assertIn("evidence, expectedRuntime)", begin)
        notify = body(HOST, "NotifySessionChanged")
        self.assertIn("EndSession(previousRuntime)", notify)
        self.assertIn("DisableAutomaticForRuntime(slot, retirementRuntime)", notify)
        disable = body(HOST, "DisableAutomaticForRuntime")
        self.assertNotIn("_runtimeSession", disable)
        self.assertIn("expectedRuntime)", disable)
        rotate = definition("PhysicsRuntime", "std::string rotatePhysicsSession(")
        self.assertIn("physicsSessionAuthorized = authorize", rotate)
        self.assertLess(rotate.index("!authorize && !physicsSessionMatches(expectedSession)"),
                        rotate.index("physicsSessionAuthorized = authorize"))
        self.assertIn("rotatePhysicsSession(false, expectedSession.c_str())",
                      definition("PhysicsRuntime", "RE::BSFixedString physicsEndSession("))
        register = definition("PhysicsRuntime", "bool registerPhysics(")
        self.assertEqual(register.count("!physicsSessionAuthorized || !physicsSessionMatches("), 2)
        self.assertIn('std::to_string(physicsSessionWorld) + "/" + std::to_string(physicsSessionRevision)', PHYSICS)
        self.assertIn("physicsProcessNonce", PHYSICS)
        self.assertIn("physicsSessionWorld != currentWorld().epoch", PHYSICS)
        self.assertIn("if (authorize) physicsSessionWorld = currentWorld().epoch.load()", rotate)

    def test_native_callbacks_release_state_mutex_before_enqueuing_skse_tasks(self):
        callbacks = (
            ("Papyrus", "bool requestCoatSurfaceAudit(", "tasks->AddTask"),
            ("MorphRuntime", "bool requestSourceBootstrap(", "tasks->AddTask"),
            ("PhysicsRuntime", "bool registerPhysics(", "tasks->AddTask"),
            ("Papyrus", "bool queueRequest(", "tasks->AddTask"),
            ("Papyrus", "bool configureMorphFamily(", "return queueRequest"),
            ("Serialization", "void ActorRuntime::load(", "queuePinCollection();"),
            ("PhysicsRuntime", "std::string rotatePhysicsSession(", "queuePinCollection();"),
            ("PhysicsRuntime", "void physicsUnregister(", "queuePinCollection();"),
        )
        for unit, start, enqueue in callbacks:
            with self.subTest(callback=start):
                code = definition(unit, start)
                mutex = "mutex" if unit == "Serialization" else "actors().mutex"
                self.assertLess(code.index(f"std::unique_lock lock({mutex})"), code.index("lock.unlock()"))
                self.assertLess(code.index("lock.unlock()"), code.index(enqueue))

        quarantine = definition("ActorRuntime", "void ActorRuntime::quarantine(")
        on_task = definition("ActorRuntime", "void ActorRuntime::quarantineOnTask(")
        self.assertNotIn("queuePinCollection", quarantine + on_task)
        self.assertIn("collectPins();", on_task)
    def test_cleanup_and_publication_use_separate_native_authority(self):
        cleanup = definition("PhysicsRuntime", "bool physicsActorCurrent(")
        snapshot = definition("PhysicsRuntime", "PhysicsBinding* findPhysicsSnapshot")
        for code in (cleanup, snapshot):
            self.assertIn("boundPhysics(*actor)", code)
        self.assertIn("cleanupAllowed", cleanup)
        self.assertNotIn("renewable", cleanup)
        self.assertNotIn("publishable", cleanup)
        self.assertNotIn("cleanupAllowed", snapshot)
        self.assertIn("publishable", snapshot)
        self.assertIn("physicsRoots.size() >= 16", PHYSICS)

    def test_third_person_parts_are_pinned_before_comparison_and_retired_on_main_task(self):
        context = definition("PhysicsRuntime", "bool observePhysicsContext(")
        retain = "currentParts[slot].reset(biped->objects[slot].partClone.get())"
        retain_buffered = "currentParts[claw::physicsBipedSlotCount + slot].reset(biped->bufferedObjects[slot].partClone.get())"
        compare = "state.physicsAuthority.observe(stamp)"
        turnover = "lease.parts = std::move(currentParts)"
        self.assertIn("actor->GetBiped(false)", context)
        self.assertNotIn("GetBiped(true)", context)
        self.assertIn("static_assert(claw::physicsBipedSlotCount == RE::BIPED_OBJECTS::kTotal)", context)
        self.assertLess(context.index("physicsRoots.size() >= 16"), context.index(retain))
        for pin in (retain, retain_buffered):
            self.assertLess(context.index(pin), context.index(compare))
        self.assertLess(context.index(compare), context.index(turnover))
        self.assertIn("stamp.partClones[i] = reinterpret_cast<std::uintptr_t>(currentParts[i].get())", context)
        lease = definition("PhysicsRuntime", "struct PhysicsRootLease {")
        self.assertIn("std::array<RE::NiPointer<RE::NiAVObject>, claw::physicsBipedPartCount> parts", lease)
        self.assertIn("*new std::map<RE::FormID, PhysicsRootLease>()", PHYSICS)
        collector = definition("PhysicsRuntime", "void collectPhysicsRoots(")
        self.assertLess(collector.index("physicsAuthority.forgetStamp()"), collector.index("physicsRoots.erase(it)"))
        self.assertEqual(PHYSICS.count("physicsRoots.erase("), 1)
        self.assertNotIn("physicsRoots.clear(", PHYSICS)
        collect = definition("Lifecycle", "void collectPins(")
        self.assertLess(collect.index("collectActorPins()"), collect.index("collectPlayerRig()"))
        self.assertLess(collect.index("collectPlayerRig()"), collect.index("collectPhysicsRoots()"))

if __name__ == "__main__": unittest.main()
