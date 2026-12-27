#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>
#include <PluginAPI.h>
#include "FsmpOwnership.h"
#include "StockFsmpWriteAdmission.h"
#include <BulletDynamics/Dynamics/btRigidBody.h>
#include <BulletDynamics/ConstraintSolver/btTypedConstraint.h>

#include <Windows.h>
#include <bcrypt.h>
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <string>
#include <string_view>
#include <vector>

namespace {

constexpr std::string_view name = "CLAWStockFsmpMatrixReader";
constexpr auto wolfRace = RE::FormID{0x000CDD84};
constexpr auto wolfArmor = RE::FormID{0x000CDD86};
constexpr auto wolfAddon = RE::FormID{0x000CDD87};
constexpr std::string_view prefix = "hdtSSEPhysics_AutoRename_Armor_";
constexpr std::array roles{
    std::string_view{"CLAW Belly Motion"}, std::string_view{"CLAW Belly Lower Motion"},
    std::string_view{"NPC L Breast P1"}, std::string_view{"NPC R Breast P1"}
};
constexpr std::array parents{
    std::string_view{"NPC Spine [Spn0]"}, std::string_view{"NPC Spine [Spn0]"},
    std::string_view{"NPC L PreBreast P1"}, std::string_view{"NPC R PreBreast P1"}
};
constexpr std::array shapes{
    std::string_view{"body"}, std::string_view{"fur_belly"},
    std::string_view{"body_CLAWChest"}, std::string_view{"fur_chest"}
};
constexpr std::array masses{.100F, .045F, .05F, .05F};
constexpr std::array inverseY{1.01F, 1.03F, 1.05F, 1.07F};
constexpr std::array inverseZ{1.02F, 1.04F, 1.06F, 1.08F};
constexpr std::array expectedLinks{3, 2, 1, 1};
constexpr auto sampleFreshness = std::chrono::milliseconds{220};
using Clock = std::chrono::steady_clock;
constexpr auto solverFreshness = std::chrono::milliseconds{80};
constexpr float anchorRadiusSq = 144.F;
constexpr float maxMotionGU = 20.F;

static_assert(BT_BULLET_VERSION == 325);
static_assert(sizeof(btTransform) == 64 && sizeof(btRigidBody) == 784 &&
              sizeof(btCollisionObject) == 384 && sizeof(btTypedConstraint) == 80);
static_assert(sizeof(btAlignedObjectArray<btCollisionObject*>) == 32 && sizeof(btScalar) == 4);
static_assert(D6_SPRING_2_CONSTRAINT_TYPE == 12);

struct SkinSlot {
    RE::NiPointer<RE::BSGeometry> shape;
    const RE::NiSkinInstance* skin{};
    unsigned index{};
};

struct NodeBinding {
    RE::NiPointer<RE::NiNode> node;
    RE::NiPointer<RE::NiNode> parent;
    RE::NiTransform rest{};
    RE::NiTransform latest{};
    bool owns{};
    std::array<SkinSlot, shapes.size()> skins{};
};

struct Scope {
    std::uint64_t generation{};
    unsigned mask{};
    bool male{};
    std::array<float, roles.size()> scale{};
    std::array<float, roles.size()> anchorScale{};
    Clock::time_point at{};
    std::uintptr_t skeleton{};
    std::uintptr_t pelvis{};
    std::array<std::uintptr_t, roles.size()> nodes{};
    std::array<std::uintptr_t, roles.size()> anchors{};
};

enum class Match { awaitingScope, outOfBounds, signature, peers, ambiguous, topology, complete };
constexpr std::array<std::string_view, 7> outcome{
    "awaiting-scope", "array-bounds", "signature", "peers", "ambiguous", "topology", "complete"
};

// Only identity tokens cross the solver/main-thread boundary. Native objects
// are never dereferenced using the retained scope, including after a long frame.
bool sameBinding(const Scope& before, const Scope& after)
{
    return before.generation && before.skeleton && before.mask &&
           before.generation == after.generation && before.skeleton == after.skeleton &&
           before.mask == after.mask && before.male == after.male && before.pelvis == after.pelvis &&
           before.nodes == after.nodes && before.anchors == after.anchors &&
           before.scale == after.scale && before.anchorScale == after.anchorScale;
}

struct Receipt {
    Scope observed{};
    std::uint64_t generation{};
    std::uint64_t step{};
    Clock::time_point at{};
    std::array<RE::NiTransform, roles.size()> world{};
    std::array<RE::NiTransform, roles.size()> anchorWorld{};
    std::array<RE::NiPoint3, roles.size()> anchorVelocity{};
    RE::NiPoint3 pelvisWorld{};
    RE::NiPoint3 pelvisVelocity{};
    std::array<unsigned, roles.size()> matches{};
    std::array<unsigned, roles.size()> signatures{};
    std::array<unsigned, roles.size()> edges{};
    unsigned foreign{};
    unsigned owned{};
    float scopeAgeMs{};
    Match match{Match::awaitingScope};
};

struct State {
    std::ofstream log;
    RE::NiPointer<RE::NiAVObject> root;
    RE::NiPointer<RE::NiAVObject> mesh;
    RE::NiPointer<RE::NiAVObject> skeleton;
    std::array<NodeBinding, roles.size()> bindings{};
    std::atomic<DWORD> thread{};
    std::atomic<bool> reset{};
    std::atomic<bool> worldSuspended{};
    std::atomic<bool> monitoring{};
    std::atomic<bool> stopping{};
    PTP_TIMER heartbeat{};
    Clock::time_point lastWrite{};
    std::atomic<std::uint64_t> steps{};
    unsigned mask{};
    bool male{};
    unsigned maleRoute{}, femaleRoute{};
    bool accepted{};
    bool generationRefused{};
    bool providerSeen{};
    claw::fsmp::ProviderLayout providerLayout{};
    std::array<unsigned, 3> lastOwners{};
    std::atomic<bool> providerReady{};
    std::atomic<bool> dataLoaded{};
    std::atomic<bool> modelsScheduled{};
    std::uint64_t lastBindTry{};
    std::uint64_t generation{};
    std::uint64_t calls{};
    std::uint64_t writes{};
    std::uint64_t noMatchCount{};
    unsigned recovery{};
    std::mutex mailbox;
    Scope scope{};
    Receipt receipt{};
    bool queued{};
};
State& state = *new State();
const SKSE::TaskInterface* tasks{};

constexpr bool enabled(unsigned mask, std::size_t index) { return (mask & (1u << index)) != 0; }

struct RoutePin {
    bool male;
    unsigned roleMask;
    std::string_view xml, nif0, nif1;
};
#include "RoutePins.inc"

std::string_view objectName(const RE::NiAVObject& object)
{
    return object.name.c_str() ? object.name.c_str() : "";
}

bool valid(const RE::NiTransform& t)
{
    if (!std::isfinite(t.scale) || t.scale < 0.1F || t.scale > 10.F ||
        !std::isfinite(t.translate.x) || !std::isfinite(t.translate.y) || !std::isfinite(t.translate.z)) return false;
    for (const auto& row : t.rotate.entry) {
        for (const auto v : row) {
            if (!std::isfinite(v) || std::abs(v) > 1.1F) return false;
        }
    }
    return true;
}

bool attachedTo(const RE::NiAVObject* object, const RE::NiAVObject* root)
{
    for (unsigned level = 0; object && level < 48; ++level) {
        if (object == root) return true;
        const auto* parent = object->parent;
        if (!parent) return false;
        const auto& children = parent->GetChildren();
        if (std::ranges::none_of(children, [object](const auto& child) { return child.get() == object; })) return false;
        object = parent;
    }
    return false;
}

bool named(std::string_view node, std::string_view role)
{
    if (node == role) return true;
    if (!node.starts_with(prefix)) return false;
    node.remove_prefix(prefix.size());
    if (node.size() != 9 + role.size() || node[8] != ' ' || node.substr(9) != role) return false;
    return std::ranges::all_of(node.substr(0, 8), [](char c) {
        return (c >= '0' && c <= '9') || (c >= 'A' && c <= 'F');
    });
}

bool scanGeometry(RE::NiAVObject& mesh, unsigned shapeMask, std::array<RE::BSGeometry*, shapes.size()>& result)
{
    std::array<RE::NiAVObject*, 512> pending{};
    std::array<RE::BSFixedString, shapes.size()> expected;
    for (std::size_t i = 0; i < shapes.size(); ++i) {
        expected[i] = RE::BSFixedString{shapes[i].data()};
    }
    std::string observed;
    std::size_t size{1};
    std::size_t seen{};
    pending[0] = &mesh;
    while (size) {
        auto* next = pending[--size];
        if (++seen > pending.size()) return false;
        if (auto* branch = next->AsNode()) {
            for (const auto& child : branch->GetChildren()) {
                if (!child) continue;
                if (size == pending.size()) return false;
                pending[size++] = child.get();
            }
        } else if (auto* shape = next->AsGeometry()) {
            const auto role = std::ranges::find(expected, shape->name);
            if (observed.size() < 750) {
                observed.append(objectName(*shape));
                observed.push_back(';');
            }
            if (role != expected.end() && enabled(shapeMask, role - expected.begin())) {
                auto& entry = result[role - expected.begin()];
                if (entry) return false;
                entry = shape;
            }
        }
    }
    bool complete = true;
    for (std::size_t i = 0; i < shapes.size(); ++i) {
        if (enabled(shapeMask, i) && !result[i]) complete = false;
    }
    if (complete) return true;
    state.log << "OBSERVED shape names " << observed << std::endl;
    return false;
}

bool findBindings(RE::NiAVObject& root, RE::NiAVObject& mesh, unsigned mask)
{
    std::array<RE::BSGeometry*, shapes.size()> geometry{};
    const unsigned shapeMask = ((mask & 0b0011) ? 0b0011u : 0u) | ((mask & 0b1100) ? 0b1110u : 0u);
    if (!scanGeometry(mesh, shapeMask, geometry)) {
        state.log << "REFUSE four named geometry roles missing or ambiguous" << std::endl;
        return false;
    }
    std::array<NodeBinding, roles.size()> good{};
    std::array<unsigned, roles.size()> shapeSupport{};
    for (std::size_t k = 0; k < geometry.size(); ++k) {
        if (!enabled(shapeMask, k)) continue;
        const auto skin = geometry[k]->GetGeometryRuntimeData().skinInstance;
        if (!skin || !skin->skinData || !skin->bones || skin->skinData->GetBoneCount() > 128) return false;
        for (unsigned i = 0; i < skin->skinData->GetBoneCount(); ++i) {
            auto* candidate = skin->bones[i] ? skin->bones[i]->AsNode() : nullptr;
            if (!candidate) continue;
            for (std::size_t j = 0; j < roles.size(); ++j) {
                if (!enabled(mask, j) || !named(objectName(*candidate), roles[j])) continue;
                auto& slot = good[j];
                auto* parent = candidate->parent;
                if (!parent || objectName(*parent) != parents[j] ||
                    !attachedTo(candidate, &root) ||
                    (slot.node && slot.node.get() != candidate) || !valid(candidate->local)) {
                    state.log << "REFUSE role/parent path/name ambiguity for " << roles[j] << std::endl;
                    return false;
                }
                if (slot.skins[k].shape) return false;
                if (!slot.node) {
                    slot.node.reset(candidate);
                    slot.parent.reset(parent);
                    slot.rest = candidate->local;
                }
                slot.skins[k] = {RE::NiPointer<RE::BSGeometry>{geometry[k]}, skin.get(), i};
                shapeSupport[j] |= 1u << k;
            }
        }
    }
    for (std::size_t j = 0; j < roles.size(); ++j) {
        // Check every weighted skin/fur layer in the exact female fixture.
        if (!enabled(mask, j)) continue;
        const unsigned required = j < 2 ? 0b0011 : 0b1110;
        if (!good[j].node || (shapeSupport[j] & required) != required) {
            state.log << "REFUSE missing skin support for " << roles[j] << " mask=" << shapeSupport[j] << std::endl;
            return false;
        }
    }
    state.bindings = std::move(good);
    for (std::size_t j = 0; j < roles.size(); ++j) {
        if (!enabled(mask, j)) continue;
        const auto& bound = state.bindings[j];
        state.log << "BIND node=" << objectName(*bound.node) << " parent=" << objectName(*bound.parent)
                  << " shapeMask=" << shapeSupport[j] << " rest-local=(" << bound.rest.translate.x << ','
                  << bound.rest.translate.y << ',' << bound.rest.translate.z << ')' << std::endl;
    }
    return true;
}

std::pair<unsigned, unsigned> restoreLocalPose()
{
    unsigned restored{}, displaced{};
    for (auto& slot : state.bindings) {
        if (!slot.node || !slot.owns) continue;
        if (slot.node->local == slot.latest) {
            slot.node->local = slot.rest;
            if (slot.node->parent == slot.parent.get() && valid(slot.parent->world)) {
                slot.node->world = slot.parent->world * slot.rest;
            }
            ++restored;
        } else {
            ++displaced;
        }
        slot.owns = false;
    }
    return {restored, displaced};
}

void restore(const char* reason, bool retain)
{
    unsigned restored{}, displaced{}, neutral{};
    for (auto& slot : state.bindings) {
        if (!slot.node) continue;
        if (slot.node->local == slot.rest) {
            ++neutral;
        } else if (slot.owns && slot.node->local == slot.latest) {
            slot.node->local = slot.rest;
            if (slot.node->parent == slot.parent.get() && valid(slot.parent->world)) {
                slot.node->world = slot.parent->world * slot.rest;
            }
            ++restored;
        } else if (slot.owns) {
            ++displaced;
        }
        slot.owns = false;
    }
    state.lastWrite = {};
    if (restored || displaced || (!retain && state.root)) {
        state.log << "CLEAR reason=" << reason << " restored=" << restored
                  << " otherOwner=" << displaced << " neutral=" << neutral << " writes=" << state.writes << std::endl;
    }
    if (!retain) {
        state.monitoring = false;
        state.bindings = {};
        state.root.reset();
        state.mesh.reset();
        state.skeleton.reset();
        state.accepted = false;
        state.generationRefused = false;
        state.lastBindTry = 0;
        state.recovery = 0;
        std::lock_guard lock(state.mailbox);
        state.scope = {};
    }
}

RE::NiTransform copyTransform(const btTransform& t, float scale)
{
    RE::NiTransform out{};
    auto p = t.getOrigin();
    out.translate = {p.x(), p.y(), p.z()};
    out.scale = scale;
    auto b = t.getBasis();
    for (unsigned i = 0; i < 3; ++i) {
        for (unsigned j = 0; j < 3; ++j) out.rotate.entry[i][j] = b[i][j];
    }
    return out;
}

float dot(const RE::NiPoint3& a, const RE::NiPoint3& b)
{
    return a.x * b.x + a.y * b.y + a.z * b.z;
}

bool inAnchorSweep(const RE::NiPoint3& point, const RE::NiPoint3& where,
                   const RE::NiPoint3& low, const RE::NiPoint3& high)
{
    const auto from = point - (where + low);
    const auto axis = high - low;
    const float d2 = axis.SqrLength();
    const auto residual = d2 > 0.0001F ? from - axis * std::clamp(dot(from, axis) / d2, 0.F, 1.F) : from;
    return residual.SqrLength() <= anchorRadiusSq;
}

RE::NiPoint3 boundedMotion(RE::NiPoint3 move)
{
    const auto lengthSq = move.SqrLength();
    if (lengthSq > maxMotionGU * maxMotionGU) return move * (maxMotionGU / std::sqrt(lengthSq));
    return move;
}

RE::NiPoint3 copyPoint(const btVector3& point)
{
    return {point.x(), point.y(), point.z()};
}

bool anchorNear(const RE::NiPoint3& actual, const RE::NiPoint3& origin, const RE::NiPoint3& velocity, float age)
{
    const float speedSq = velocity.SqrLength();
    if (!std::isfinite(speedSq) || speedSq > 800.F * 800.F) return false;
    return inAnchorSweep(actual, origin, boundedMotion(velocity * -.016F), boundedMotion(velocity * (age + .016F)));
}

bool currentMember(const btAlignedObjectArray<btCollisionObject*>& objects, const btRigidBody* body)
{
    for (int i = 0; i < objects.size(); ++i) {
        if (objects[i] == body) return true;
    }
    return false;
}

using Peers = std::array<const btRigidBody*, 3>;

bool readPeers(btRigidBody& body, int count, const btAlignedObjectArray<btCollisionObject*>& objects, Peers& peers)
{
    if (body.getNumConstraintRefs() != count) return false;
    for (int i = 0; i < count; ++i) {
        const auto* edge = body.getConstraintRef(i);
        if (!edge || edge->getConstraintType() != D6_SPRING_2_CONSTRAINT_TYPE || !edge->isEnabled()) return false;
        const auto* a = &edge->getRigidBodyA();
        const auto* b = &edge->getRigidBodyB();
        if ((a == &body) == (b == &body)) return false;
        const auto* peer = a == &body ? b : a;
        if (!currentMember(objects, peer)) return false;
        for (int prior = 0; prior < i; ++prior) {
            if (peers[prior] == peer) return false;
        }
        peers[i] = peer;
    }
    return true;
}

bool signature(const btRigidBody& body, std::size_t role, float scale, bool male)
{
    if (body.isStaticOrKinematicObject()) return false;
    const auto inv = body.getInvInertiaDiagLocal();
    if (!(inv.x() > 0.F && inv.y() > 0.F && inv.z() > 0.F)) return false;
    const float observedMass = 1.0F / body.getInvMass();
    const float nominal = male ? .16F : masses[role];
    return std::abs(observedMass / (nominal * scale * scale * scale) - 1.F) <= .015F &&
           std::abs(inv.x() / inv.y() - inverseY[role]) <= .00015F &&
           std::abs(inv.x() / inv.z() - inverseZ[role]) <= .00015F;
}

bool uniqueAnchor(const Peers& peers, const btRigidBody*& out, const btRigidBody* ignored = nullptr)
{
    for (const auto* peer : peers) {
        if (!peer || peer == ignored || !peer->isStaticOrKinematicObject()) continue;
        if (out) return false;
        out = peer;
    }
    return out != nullptr;
}

Receipt collect(const hdt::PostStepEvent& event, const Scope& scope, std::uint64_t id)
{
    Receipt result{};
    result.step = id;
    result.generation = scope.generation;
    result.at = Clock::now();
    // A slow *previous* game frame is not the age of this solution.
    // The live binding must match again on the main thread before every write.
    if (!scope.generation || !scope.skeleton || result.at < scope.at) return result;
    result.observed = scope;
    result.scopeAgeMs = std::chrono::duration<float, std::milli>{result.at - scope.at}.count();

    const auto& objects = event.objects;
    if (objects.size() <= 0 || objects.size() > 512) {
        result.match = Match::outOfBounds;
        return result;
    }
    std::array<const btRigidBody*, roles.size()> matched{};
    std::array<Peers, roles.size()> chosen{};
    for (int i = 0; i < objects.size(); ++i) {
        auto* rigid = objects[i] ? btRigidBody::upcast(objects[i]) : nullptr;
        if (!rigid) continue;
        for (std::size_t j = 0; j < roles.size(); ++j) {
            if (!enabled(scope.mask, j) || !signature(*rigid, j, scope.scale[j], scope.male)) continue;
            ++result.signatures[j];
            const auto owner = claw::fsmp::readBoneOwner(*rigid, state.providerLayout);
            if (!owner) continue;
            Peers peers{};
            if (!readPeers(*rigid, scope.male ? 1 : expectedLinks[j], objects, peers)) continue;
            if (owner->skeleton != scope.skeleton) {
                ++result.foreign;
                continue;
            }
            if (owner->node != scope.nodes[j]) continue;
            ++result.owned;
            ++result.edges[j];
            ++result.matches[j];
            matched[j] = rigid;
            chosen[j] = peers;
        }
    }
    if (std::ranges::any_of(result.edges, [](unsigned n) { return n > 1; })) {
        result.match = Match::ambiguous;
        return result;
    }
    for (std::size_t i = 0; i < roles.size(); ++i) {
        if (!enabled(scope.mask, i) || result.matches[i]) continue;
        result.match = !result.signatures[i] ? Match::signature : Match::peers;
        return result;
    }

    std::array<const btRigidBody*, roles.size()> anchors{};
    auto ownsAnchor = [&](const btRigidBody* body, std::uintptr_t expected) {
        // readPeers established current membership for every endpoint.
        const auto owner = body ? claw::fsmp::readBoneOwner(*body, state.providerLayout) : std::nullopt;
        return owner && owner->skeleton == scope.skeleton && owner->node == expected;
    };
    if (scope.male) {
        if (!uniqueAnchor(chosen[0], anchors[0])) {
            result.match = Match::topology;
            return result;
        }
    } else {
        if (scope.mask & 0b0011) {
            const btRigidBody* pelvis{};
            if (!uniqueAnchor(chosen[1], pelvis) ||
                std::ranges::find(chosen[0], matched[1]) == chosen[0].end() ||
                std::ranges::find(chosen[1], matched[0]) == chosen[1].end() ||
                std::ranges::find(chosen[0], pelvis) == chosen[0].end() ||
                !uniqueAnchor(chosen[0], anchors[0], pelvis) || !ownsAnchor(pelvis, scope.pelvis)) {
                result.match = Match::topology;
                return result;
            }
            anchors[1] = anchors[0];
            result.pelvisWorld = copyPoint(pelvis->getWorldTransform().getOrigin());
            result.pelvisVelocity = copyPoint(pelvis->getLinearVelocity());
        }
        if ((scope.mask & 0b1100) &&
            (!uniqueAnchor(chosen[2], anchors[2]) ||
             !uniqueAnchor(chosen[3], anchors[3]) || anchors[2] == anchors[3])) {
            result.match = Match::topology;
            return result;
        }
    }
    for (std::size_t j = 0; j < roles.size(); ++j) {
        if (!enabled(scope.mask, j)) continue;
        if (!ownsAnchor(anchors[j], scope.anchors[j])) {
            result.match = Match::topology;
            return result;
        }
        auto pose = matched[j]->getWorldTransform();
        if (j > 1) {
            // Public XML COM has identity basis. FSMP scales its translation with the dynamic bone.
            const btVector3 com{-2.63282709e-06F, 1.32919884F, 1.49439991F};
            pose.getOrigin() -= pose.getBasis() * (com * scope.scale[j]);
        }
        result.world[j] = copyTransform(pose, scope.scale[j]);
        result.anchorWorld[j] = copyTransform(anchors[j]->getWorldTransform(), scope.anchorScale[j]);
        result.anchorVelocity[j] = copyPoint(anchors[j]->getLinearVelocity());
    }
    result.match = Match::complete;
    return result;
}

bool publishScope(RE::NiAVObject& root, Scope& next)
{
    next.at = Clock::now();
    next.generation = state.generation;
    next.mask = state.mask;
    next.male = state.male;
    auto* skeleton = state.skeleton.get();
    if (!skeleton || !attachedTo(skeleton, &root)) return false;
    next.skeleton = reinterpret_cast<std::uintptr_t>(skeleton);
    if (!state.male && (state.mask & 0b0011)) {
        auto* pelvis = skeleton->GetObjectByName(RE::BSFixedString{"NPC Pelvis [Pelv]"});
        if (!pelvis || !attachedTo(pelvis, skeleton)) return false;
        next.pelvis = reinterpret_cast<std::uintptr_t>(pelvis);
    }
    for (std::size_t i = 0; i < roles.size(); ++i) {
        if (!enabled(state.mask, i)) continue;
        const auto& current = state.bindings[i];
        if (current.node->parent != current.parent.get() || !attachedTo(current.node.get(), &root) ||
            !valid(current.parent->world) || !valid(current.node->world)) return false;
        if (!attachedTo(current.node.get(), skeleton)) return false;
        for (const auto& slot : current.skins) {
            if (!slot.shape) continue;
            if (!attachedTo(slot.shape.get(), state.mesh.get())) return false;
            const auto& skin = slot.shape->GetGeometryRuntimeData().skinInstance;
            if (!skin || skin.get() != slot.skin || !skin->skinData || !skin->bones ||
                slot.index >= skin->skinData->GetBoneCount() || skin->bones[slot.index] != current.node.get()) {
                return false;
            }
        }
        next.nodes[i] = reinterpret_cast<std::uintptr_t>(current.node.get());
        next.anchors[i] = reinterpret_cast<std::uintptr_t>(current.parent.get());
        next.scale[i] = current.node->world.scale;
        next.anchorScale[i] = current.parent->world.scale;
    }
    std::lock_guard lock(state.mailbox);
    state.scope = next;
    return true;
}

void rejectMain(const Receipt& step, const char* why)
{
    auto& rejects = state.noMatchCount;
    ++rejects;
    if (rejects <= 20 || rejects % 24 == 0) {
        state.log << "REJECT stage=main step=" << step.step << " reason=" << why
                  << " ageMs=" << std::chrono::duration<float, std::milli>{Clock::now() - step.at}.count() << std::endl;
    }
    restore(why, true);
    state.recovery = 3;
}

void update(const Receipt& step)
{
    ++state.calls;
    const auto* main = RE::Main::GetSingleton();
    if (main && main->GetRuntimeData().quitGame) {
        state.stopping = true;
        if (state.heartbeat) SetThreadpoolTimer(state.heartbeat, nullptr, 0, 0);
        restore("game quit", false);
        return;
    }
    if (state.reset.exchange(false)) restore("SKSE load transition", false);
    if (state.worldSuspended) return;
    auto* player = RE::PlayerCharacter::GetSingleton();
    const auto* race = player ? player->GetRace() : nullptr;
    const auto* base = player ? player->GetActorBase() : nullptr;
    if (!race || race->GetFormID() != wolfRace || !base) {
        restore("not werewolf", false);
        return;
    }
    const bool male = base->GetSex() == RE::SEX::kMale;
    const auto route = male ? state.maleRoute : state.femaleRoute;
    if (!route) {
        restore("installed route disabled or unproven", false);
        return;
    }
    auto* root = player->Get3D(false);
    const auto biped = player->GetBiped(false);
    if (!root || !player->loadedData || player->loadedData->data3D.get() != root ||
        !biped || biped->actorRef.get().get() != player) {
        restore("player model absent", false);
        return;
    }
    const auto& part = biped->objects[RE::BIPED_OBJECTS::kBody];
    if (!part.item || part.item->GetFormID() != wolfArmor || !part.addon || part.addon->GetFormID() != wolfAddon ||
        !part.partClone || !attachedTo(part.partClone.get(), root)) {
        restore("unrecognized wolf armor", false);
        return;
    }
    auto* mesh = part.partClone.get();
    auto* skeleton = root->GetObjectByName(RE::BSFixedString{"NPC"});
    if (!skeleton || !skeleton->AsNode() || !attachedTo(skeleton, root)) {
        restore("player skeleton absent", false);
        return;
    }
    if (state.root.get() != root || state.mesh.get() != mesh || state.skeleton.get() != skeleton ||
        state.mask != route || state.male != male) {
        restore("new body/root", false);
        state.root.reset(root);
        state.mesh.reset(mesh);
        state.skeleton.reset(skeleton);
        state.lastOwners = {};
        state.mask = route;
        state.male = male;
        ++state.generation;
    }
    if (state.generationRefused) return;
    if (!state.accepted && (!state.lastBindTry || state.calls - state.lastBindTry >= 60)) {
        state.lastBindTry = state.calls;
        state.accepted = findBindings(*root, *mesh, state.mask);
    }
    if (!state.accepted) return;
    state.monitoring = true;
    Scope current{};
    if (!publishScope(*root, current)) {
        restore("broken actor hierarchy", false);
        return;
    }
    auto* ui = RE::UI::GetSingleton();
    if (ui && ui->GameIsPaused()) return;
    if (!step.generation || step.generation != state.generation) {
        if (state.lastWrite != Clock::time_point{} && ui &&
            Clock::now() - state.lastWrite > sampleFreshness) {
            restore("heartbeat solver receipt expired", true);
            state.recovery = 3;
        }
        return;
    }
    if (step.match == Match::complete && !sameBinding(step.observed, current)) {
        rejectMain(step, "changed binding during solver sample");
        return;
    }
    const auto solverAge = Clock::now() - step.at;
    if (step.match == Match::complete && (solverAge < Clock::duration::zero() || solverAge > solverFreshness)) {
        rejectMain(step, "stale solver receipt");
        return;
    }
    const int admitted = ClawStockFsmpWriteAdmission(state.providerReady ? 1 : 0,
                                                     step.match == Match::complete ? 1 : 0);
    const std::array ownerCounts{static_cast<unsigned>(admitted), step.owned, step.foreign};
    const auto reportOwners = [&] {
        state.lastOwners = ownerCounts;
        state.log << "OWNERS actor=00000014 step=" << step.step << " accepted=" << admitted
                  << " owned=" << step.owned << " foreign=" << step.foreign << std::endl;
    };
    if (!admitted) {
        if (state.lastOwners != ownerCounts || step.step % 96 == 0) reportOwners();
        ++state.noMatchCount;
        if (state.noMatchCount <= 20 || state.noMatchCount % 24 == 0) {
            auto report = [&](std::string_view label, const auto& counts) {
                state.log << ' ' << label << '=' << counts[0] << ',' << counts[1] << ',' << counts[2] << ',' << counts[3];
            };
            state.log << "NO_MATCH step=" << step.step << " status=" << outcome[static_cast<unsigned>(step.match)];
            report("matches", step.matches);
            report("signatures", step.signatures);
            report("peers", step.edges);
            state.log << " scopeAgeMs=" << step.scopeAgeMs
                      << " solverAgeMs=" << std::chrono::duration<float, std::milli>{solverAge}.count() << std::endl;
        }
        restore("solver sample unavailable", true);
        state.recovery = 3;
        return;
    }

    const auto age = std::chrono::duration<float>{solverAge}.count();
    if (!state.male && (state.mask & 0b0011)) {
        const auto* pelvis = root->GetObjectByName(RE::BSFixedString{"NPC Pelvis [Pelv]"});
        if (!pelvis || !attachedTo(pelvis, root) || !valid(pelvis->world) ||
            !anchorNear(pelvis->world.translate, step.pelvisWorld, step.pelvisVelocity, age)) {
            rejectMain(step, "pelvis outside current player solver corridor");
            return;
        }
    }
    std::array<RE::NiTransform, roles.size()> candidate{};
    std::array<RE::NiTransform, roles.size()> visible{};
    for (std::size_t j = 0; j < roles.size(); ++j) {
        if (!enabled(state.mask, j)) continue;
        const auto& slot = state.bindings[j];
        if (slot.node->local != slot.rest && (!slot.owns || slot.node->local != slot.latest)) {
            restore("another local owner", true);
            state.generationRefused = true;
            return;
        }
        if (!valid(step.anchorWorld[j]) || !valid(step.world[j])) {
            rejectMain(step, "unavailable solved frame");
            return;
        }
        candidate[j] = step.anchorWorld[j].Invert() * step.world[j];
        candidate[j].scale = slot.rest.scale;
        visible[j] = slot.parent->world * candidate[j];
        const auto offset = candidate[j].translate - slot.rest.translate;
        if (!valid(candidate[j]) || !valid(visible[j]) || offset.SqrLength() > 400.F) {
            rejectMain(step, "invalid driver transform");
            return;
        }
        if (!anchorNear(slot.parent->world.translate, step.anchorWorld[j].translate, step.anchorVelocity[j], age)) {
            rejectMain(step, "anchor outside current player solver corridor");
            return;
        }
    }
    if (state.recovery) {
        if (--state.recovery) return;
        state.log << "RECOVER step=" << step.step << std::endl;
    }
    ++state.writes;
    const bool recordWrite = state.lastOwners != ownerCounts || state.writes <= 4 || state.writes % 8 == 0;
    if (recordWrite) reportOwners();
    state.lastWrite = Clock::now();
    for (std::size_t j = 0; j < roles.size(); ++j) {
        if (!enabled(state.mask, j)) continue;
        auto& slot = state.bindings[j];
        const auto expected = slot.parent->world * slot.rest;
        const auto residual = visible[j].translate - expected.translate;
        slot.latest = candidate[j];
        slot.node->local = slot.latest;
        slot.node->world = visible[j];
        slot.owns = true;
        if (recordWrite) {
            state.log << "WRITE callback=" << step.step << " node=" << roles[j]
                      << " world-relative-rest=(" << residual.x << ',' << residual.y << ',' << residual.z << ')'
                      << " localZ=" << slot.latest.translate.z
                      << " scopeAgeMs=" << step.scopeAgeMs
                      << " writerSteadyNs=" << std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now().time_since_epoch()).count()
                      << " solverSteadyNs=" << std::chrono::duration_cast<std::chrono::nanoseconds>(step.at.time_since_epoch()).count()
                      << " solverAgeMs=" << age * 1000.F << " anchorSpeedGU=" << step.anchorVelocity[j].Length()
                      << " actor=00000014 generation=" << state.generation << std::endl;
        }
    }
}

void drain()
{
    if (!state.thread) state.thread = GetCurrentThreadId();
    Receipt current{};
    {
        std::lock_guard lock(state.mailbox);
        state.queued = false;
        current = state.receipt;
        state.receipt = {};
    }
    if (GetCurrentThreadId() != state.thread) return;
    try {
        update(current);
    } catch (...) {
        restore("diagnostic exception", false);
    }
}

void submit(bool enqueue)
{
    if (enqueue) {
        try {
            if (state.stopping) return;
            tasks->AddTask(drain);
        } catch (...) {
            std::lock_guard lock(state.mailbox);
            state.queued = false;
        }
    }
}

struct Post final : hdt::IPostStepListener {
    RE::BSEventNotifyControl ProcessEvent(const hdt::PostStepEvent* e,
                                         RE::BSTEventSource<hdt::PostStepEvent>*) override
    {
        if (!e || !state.providerReady || state.stopping || state.worldSuspended) return RE::BSEventNotifyControl::kContinue;
        Scope scope{};
        {
            std::unique_lock lock(state.mailbox, std::try_to_lock);
            if (!lock.owns_lock()) return RE::BSEventNotifyControl::kContinue;
            scope = state.scope;
        }
        const auto data = collect(*e, scope, ++state.steps);
        bool enqueue{};
        {
            std::unique_lock lock(state.mailbox, std::try_to_lock);
            if (!lock.owns_lock()) return RE::BSEventNotifyControl::kContinue;
            state.receipt = data;
            if (!state.queued) {
                state.queued = true;
                enqueue = true;
            }
        }
        submit(enqueue);
        return RE::BSEventNotifyControl::kContinue;
    }
} post;

void lifecycleTask()
{
    bool enqueue{};
    {
        std::lock_guard lock(state.mailbox);
        if (!state.queued) {
            state.queued = true;
            enqueue = true;
        }
    }
    submit(enqueue);
}

bool startHeartbeat()
{
    HMODULE self{};
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
                           reinterpret_cast<LPCWSTR>(name.data()), &self)) return false;
    state.heartbeat = CreateThreadpoolTimer([](PTP_CALLBACK_INSTANCE, void*, PTP_TIMER) {
        if (!state.stopping && state.monitoring) lifecycleTask();
    }, nullptr, nullptr);
    if (!state.heartbeat) return false;
    ULARGE_INTEGER delay{};
    delay.QuadPart = static_cast<ULONGLONG>(-75LL * 10000LL);
    FILETIME first{delay.LowPart, delay.HighPart};
    SetThreadpoolTimer(state.heartbeat, &first, 75, 20);
    return true;
}

struct UpdateEvent final : RE::BSTEventSink<SKSE::NiNodeUpdateEvent>,
                           RE::BSTEventSink<RE::TESSwitchRaceCompleteEvent> {
    RE::BSEventNotifyControl ProcessEvent(const SKSE::NiNodeUpdateEvent* event,
                                         RE::BSTEventSource<SKSE::NiNodeUpdateEvent>*) override
    {
        if (event && state.providerReady && event->reference == RE::PlayerCharacter::GetSingleton()) {
            lifecycleTask();
        }
        return RE::BSEventNotifyControl::kContinue;
    }
    RE::BSEventNotifyControl ProcessEvent(const RE::TESSwitchRaceCompleteEvent* event,
                                         RE::BSTEventSource<RE::TESSwitchRaceCompleteEvent>*) override
    {
        if (event && state.providerReady && event->subject && event->subject->formID == 0x14) {
            lifecycleTask();
        }
        return RE::BSEventNotifyControl::kContinue;
    }
} updateEvent;

bool digest(const std::filesystem::path& file, std::array<unsigned char, 32>& actual)
{
    std::ifstream stream(file, std::ios::binary | std::ios::ate);
    const auto size = stream.tellg();
    if (!stream || size < 1 || size > 10 * 1024 * 1024) return false;
    std::vector<unsigned char> bytes(static_cast<std::size_t>(size));
    stream.seekg(0);
    if (!stream.read(reinterpret_cast<char*>(bytes.data()), size)) return false;
    BCRYPT_ALG_HANDLE algo{};
    if (BCryptOpenAlgorithmProvider(&algo, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0) return false;
    BCRYPT_HASH_HANDLE hash{};
    ULONG objectBytes{}, received{};
    const auto property = BCryptGetProperty(algo, BCRYPT_OBJECT_LENGTH, reinterpret_cast<PUCHAR>(&objectBytes),
                                            sizeof(objectBytes), &received, 0);
    const auto status = property < 0 ? property : BCryptCreateHash(algo, &hash, nullptr, 0, nullptr, 0, 0);
    const bool ok = status >= 0 && hash &&
        BCryptHashData(hash, bytes.data(), static_cast<ULONG>(bytes.size()), 0) >= 0 &&
        BCryptFinishHash(hash, actual.data(), static_cast<ULONG>(actual.size()), 0) >= 0;
    if (hash) BCryptDestroyHash(hash);
    BCryptCloseAlgorithmProvider(algo, 0);
    return ok;
}

std::filesystem::path modulePath(HMODULE module)
{
    std::array<wchar_t, 32768> file{};
    const auto length = GetModuleFileNameW(module, file.data(), static_cast<DWORD>(file.size()));
    return length && length < file.size() ? std::filesystem::path{file.data()} : std::filesystem::path{};
}

bool exactImage()
{
    const auto dll = GetModuleHandleW(L"hdtsmp64.dll");
    claw::fsmp::ImageDigest actual{};
    if (!dll || !digest(modulePath(dll), actual)) return false;
    const auto layout = claw::fsmp::providerLayout(dll, actual);
    if (!layout) return false;
    state.providerLayout = *layout;
    const auto variant = claw::fsmp::providerVariant(actual);
    state.log << "PROVIDER stock-" << (layout->apiMinor == 2 ? "4.2.0-beta.2" : "4.1.1")
              << " isa=" << variant << std::endl;
    return true;
}

std::string pin(const std::filesystem::path& file)
{
    std::array<unsigned char, 32> actual{};
    if (!digest(file, actual)) return {};
    constexpr std::string_view hex = "0123456789abcdef";
    std::string output;
    output.reserve(64);
    for (auto byte : actual) {
        output.push_back(hex[byte >> 4]);
        output.push_back(hex[byte & 15]);
    }
    return output;
}

unsigned admittedRoute(const std::filesystem::path& data, bool male)
{
    const auto xml = pin(data / "SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW" /
                         (male ? "CLAWAbdomenTrial.xml" : "CLAWAnatomyFemale.xml"));
    if (xml.empty() || std::ranges::none_of(routePins, [&](const RoutePin& r) {
            return male == r.male && xml == r.xml;
        })) return 0;
    const auto mesh = data / "Meshes/Actors/WerewolfBeast/CLAW/Gravity";
    const auto low = pin(mesh / (male ? "malebodywerewolf_0.nif" : "femalebodywerewolf_0.nif"));
    const auto high = pin(mesh / (male ? "malebodywerewolf_1.nif" : "femalebodywerewolf_1.nif"));
    const auto match = std::ranges::find_if(routePins, [&](const RoutePin& r) {
        return male == r.male && xml == r.xml && low == r.nif0 && high == r.nif1;
    });
    return match == routePins.end() ? 0 : match->roleMask;
}

// Without FSMP's skeleton merge, Skyrim can attach mesh-owned abdomen
// bones directly to NPC Root. Keep ordinary paths static, even if the
// reader itself cannot load. Only select our private meshes in memory.
void scheduleModels()
{
    if (!state.dataLoaded || !state.providerReady || state.modelsScheduled.exchange(true)) return;
    tasks->AddTask([] {
        auto* addon = RE::TESForm::LookupByID<RE::TESObjectARMA>(wolfAddon);
        if (!addon || state.stopping) return;
        const auto exe = modulePath(nullptr);
        if (exe.empty()) return;
        const auto data = exe.parent_path() / "Data/Meshes";
        const auto select = [&](bool male, unsigned& route) {
            if (!route) return;
            auto& model = addon->bipedModels[static_cast<std::size_t>(male ? RE::SEX::kMale : RE::SEX::kFemale)];
            const auto* current = model.GetModel();
            const std::string sex = male ? "male" : "female";
            const auto base = R"(Actors\WerewolfBeast\Character Assets\)" + sex;
            const auto baseline = male ? "839ecec85a13dc8c111a67d28e2d0e5934184e31c511c773fc50d272a065ba12"
                                       : "06d87776d92adce245717a22d60f97ac7cb22f60ba3598cf0cbfde9fb750e3dd";
            const auto known = [&](const char* kind) {
                const auto body = base + kind;
                return !_stricmp(current, (body + "_1.nif").c_str()) &&
                       pin(data / (body + "_0.nif")) == baseline && pin(data / current) == baseline;
            };
            if (!current || (!known("bodywerewolf") && !known("PlayerWerewolf"))) {
                state.log << "KEEP foreign model male=" << male << std::endl;
                route = 0;
                return;
            }
            const auto target = R"(Actors\WerewolfBeast\CLAW\Gravity\)" + sex + "bodywerewolf_1.nif";
            model.SetModel(target.c_str());
            state.log << "MODEL " << model.GetModel() << std::endl;
        };
        select(true, state.maleRoute);
        select(false, state.femaleRoute);
    });
}

void providerMessage(SKSE::MessagingInterface::Message* msg)
{
    if (!msg || !msg->sender || _stricmp(msg->sender, "hdtSMP64") != 0 ||
        msg->type != hdt::PluginInterface::MSG_STARTUP || msg->dataLen != 0 || !msg->data || state.providerSeen) return;
    state.providerSeen = true;
    if (!exactImage()) {
        state.log << "REFUSE unrecognized FSMP image or layout" << std::endl;
        return;
    }
    auto* provider = static_cast<hdt::PluginInterface*>(msg->data);
    const auto& [version, bullet] = provider->getVersionInfo();
    state.log << "FSMP API " << version.major << '.' << version.minor << '.' << version.patch << std::endl;
    if (!state.providerLayout.matches(version.major, version.minor, version.patch,
                                      bullet.major, bullet.minor, bullet.patch)) {
        state.log << "REFUSE API or Bullet version differs from pinned FSMP image" << std::endl;
        return;
    }
    const auto exe = modulePath(nullptr);
    if (exe.empty()) return;
    const auto data = exe.parent_path() / "Data";
    state.maleRoute = admittedRoute(data, true);
    state.femaleRoute = admittedRoute(data, false);
    state.log << "ROUTE male=" << state.maleRoute << " female=" << state.femaleRoute << std::endl;
    if (!state.maleRoute && !state.femaleRoute) return;
    if (!startHeartbeat()) {
        state.log << "REFUSE lifecycle heartbeat could not start" << std::endl;
        return;
    }
    provider->addListener(&post);
    state.providerReady = true;
    scheduleModels();
    state.log << "HEARTBEAT 75ms scope-owned main-task cleanup" << std::endl;
    state.log << "MATCH_V4 solver nodes and anchors belong to the current player skeleton" << std::endl;
    state.log << "READY stable public PostStep and exact stock ABI" << std::endl;
}

void skseMessage(SKSE::MessagingInterface::Message* msg)
{
    if (!msg) return;
    if (msg->type == SKSE::MessagingInterface::kPostLoad) {
        const bool ok = SKSE::GetMessagingInterface()->RegisterListener("hdtSMP64", providerMessage);
        state.log << "REGISTER FSMP sender=" << ok << std::endl;
        if (auto* source = SKSE::GetNiNodeUpdateEventSource()) source->AddEventSink(&updateEvent);
    } else if (msg->type == SKSE::MessagingInterface::kDataLoaded) {
        state.dataLoaded = true;
        scheduleModels();
        if (auto* source = RE::ScriptEventSourceHolder::GetSingleton()) {
            source->AddEventSink<RE::TESSwitchRaceCompleteEvent>(&updateEvent);
        }
    } else if (msg->type == SKSE::MessagingInterface::kPreLoadGame) {
        state.worldSuspended = true;
        state.reset = true;
        lifecycleTask();
    } else if (msg->type == SKSE::MessagingInterface::kPostLoadGame) {
        state.worldSuspended = msg->dataLen != 1 || reinterpret_cast<std::uintptr_t>(msg->data) != 1;
        lifecycleTask();
    } else if (msg->type == SKSE::MessagingInterface::kNewGame) {
        state.worldSuspended = false;
        state.reset = true;
        lifecycleTask();
    }
}

bool supported(const SKSE::QueryInterface* s)
{
    return s && !s->IsEditor() && s->RuntimeVersion() == SKSE::RUNTIME_SSE_1_7_104 &&
           s->SKSEVersion() >= REL::Version{2, 3, 1, 0}.pack();
}
}  // namespace

extern "C" __declspec(dllexport) constinit SKSE::PluginVersionData SKSEPlugin_Version = [] {
    SKSE::PluginVersionData v;
    v.PluginVersion({0, 0, 3, 0});
    v.PluginName(name);
    v.AuthorName("CLAW contributors");
    v.versionIndependenceEx = SKSE::PluginVersionData::kVersionIndependentEx_AddressLibraryV5;
    v.compatibleVersions[0] = SKSE::RUNTIME_SSE_1_7_104.pack();
    v.MinimumRequiredXSEVersion({2, 3, 1, 0});
    return v;
}();

extern "C" __declspec(dllexport) bool SKSEPlugin_Query(const SKSE::QueryInterface* s, SKSE::PluginInfo* info)
{
    if (!info) return false;
    info->infoVersion = SKSE::PluginInfo::kVersion;
    info->name = name.data();
    info->version = 3;
    return supported(s);
}

extern "C" __declspec(dllexport) bool SKSEPlugin_Load(const SKSE::LoadInterface* s)
{
    if (!supported(s)) return false;
    try {
        SKSE::Init(s, {.log = false});
        const auto logs = SKSE::log::log_directory();
        tasks = SKSE::GetTaskInterface();
        if (!logs || !tasks || !SKSE::GetMessagingInterface()) return false;
        state.log.open(*logs / "CLAWStockFsmpMatrixReader.log", std::ios::trunc);
        if (!state.log) return false;
        state.log << "SE 1.7.104 local carry via pinned FSMP public PostStep" << std::endl;
        return SKSE::GetMessagingInterface()->RegisterListener(skseMessage);
    } catch (...) {
        return false;
    }
}
