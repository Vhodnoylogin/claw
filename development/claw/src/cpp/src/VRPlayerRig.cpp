#include "VRPlayerRig.h"
#include "Runtime.h"
#include "claw/PhysicsAliasAssets.h"
#if defined(CLAW_VR_RECEIVER_RIG)
#include "VRContactAssets.h"
#endif
#include "claw/VRPlayerBodyRoute.h"
#include "claw/VRPlayerTemplate.h"
#include "claw/VRBeastView.h"
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>

namespace claw::runtime {

namespace {
// Public IVrikInterface001 prefix. The pointer is borrowed for the lifetime
// of the SKSE session. No private addresses, file writes or calibration calls.
struct VrikSettings {
    virtual unsigned int getBuildNumber() = 0;
    virtual double getSettingDouble(const char*) = 0;
    virtual void setSettingDouble(const char*, double) = 0;
protected:
    ~VrikSettings() = default;
};
VrikSettings* vrik{};
// These hold only scalar settings. An outstanding restore must survive a
// change of player 3D without keeping the old graph alive.
claw::vr::BeastView playerView;
claw::vr::ViewMenuGuard menuGuard;

void reportView(claw::vr::BeastView::Result result) {
    using enum claw::vr::BeastView::Result;
    switch (result) {
    case unchanged: break;
    case applied: SKSE::log::info("CLAW player view applied and verified"); break;
    case restored: SKSE::log::info("CLAW player view restored and verified"); break;
    case unavailable: SKSE::log::warn("CLAW player view skipped: VRIK unavailable or busy"); break;
    case relinquished: SKSE::log::warn("CLAW player view released: VRIK settings changed or declined"); break;
    case restoreFailed: SKSE::log::error("CLAW player view restore failed readback"); break;
    }
}

bool suspendPlayerView() {
    auto* ui = RE::UI::GetSingleton();
    return !ui || menuGuard.suspended([&](const char* name) { return ui->IsMenuOpen(name); });
}

// A single VR player can retain scene objects. No State destruction, VM callback
// or static DLL teardown releases their last references; SKSE tasks own turnover.
struct VRBodyRetention {
    RE::FormID actor{};
    std::uint64_t runtime{}, world{};
    std::array<RE::NiPointer<RE::NiAVObject>, 2> graphs;
    std::array<RE::NiPointer<RE::NiAVObject>, claw::vrBipedPartCount> parts;
    std::array<RE::NiPointer<RE::BSGeometry>, claw::targetModelRoles.size()> worldRoles;
};
auto& vrBodyRetention = *new VRBodyRetention();

// Skyrim VR resolves the player's beast slot through one shared NIF even
// when its ARMA has two model paths. Specialize only the attached player
// clone on the main task. The engine's resource and NPCs stay untouched.
void selectPlayerBody(RE::Actor& actor) {
    using namespace claw::vr;
    constexpr auto slot = RE::BIPED_OBJECTS::kBody;
    const auto* base = actor.GetActorBase();
    const auto sex = npcSex(base);
    if (!sex || actor.GetFormID() != 0x14 || base->GetFormID() != 7 || !actor.GetRace() ||
        actor.GetRace()->GetFormID() != 0xCDD84 || !actor.Is3DLoaded()) return;
    const bool female = *sex == Sex::female;
    const auto biped = actor.GetBiped(false);
    const auto first = actor.GetBiped(true);
    if (!biped || !first || first == biped || biped->actorRef.get().get() != &actor) return;
    const auto& body = biped->objects[slot];
    auto* node = body.partClone ? body.partClone->AsNode() : nullptr;
    if (!node || node->GetChildren().size() < templateSize || node->GetChildren().size() > 64) return;
    const auto* world = actor.Get3D(false);
    if (!world || !actor.loadedData || actor.loadedData->data3D.get() != world ||
        !actor.Get3D(true) || actor.Get3D(true) == world || !reciprocalPoseRoute(node, world) ||
        !body.item || body.item->GetFormID() != 0xCDD86 || !body.addon || body.addon->GetFormID() != 0xCDD87 ||
        biped->bufferedObjects[slot].partClone || first->objects[slot].partClone ||
        first->bufferedObjects[slot].partClone) return;
    std::array<TemplateShape, templateSize> rows{};
    std::array<RE::NiPointer<RE::BSGeometry>, templateSize> refs{};
    std::size_t n{};
    for (const auto& child : node->GetChildren()) {
        if (!child) continue;
        auto* g = child->AsGeometry();
        if (!g || g->parent != node || n == refs.size()) return;
        rows[n] = {boundedPhysicsAliasText(g->name.c_str()), physicsAliasBodyTri(g)};
        // Sparse arrays can keep their old capacity after selection.
        if (!rows[n].name.starts_with("CLAW_")) return;
        refs[n++].reset(g);
    }
    const auto selection = selectPlayerShapes(female, std::span(rows).first(n));
    if (!selection) return;
    const auto& assets = playerBodyAssets(female);
    if (!assets.failure.empty()) {
        SKSE::log::warn("CLAW VR body refused modified input {}", assets.failure);
        return;
    }
    // Allocate canonical names before mutating anything. Keep every child alive
    // until the graph is committed or the original hidden set is reattached.
    std::array<RE::BSFixedString, templateSize> names{};
    for (std::size_t i = 0; i < n; ++i) if ((*selection)[i].keep)
        names[i] = RE::BSFixedString((*selection)[i].name.data());
    for (std::size_t i = 0; i < n; ++i) if (!(*selection)[i].keep) {
        node->DetachChild(refs[i].get());
        if (refs[i]->parent) {
            for (std::size_t j = 0; j < i; ++j)
                if (!(*selection)[j].keep && !refs[j]->parent) node->AttachChild(refs[j].get(), true);
            SKSE::log::warn("CLAW VR player selection rolled back");
            return;
        }
    }
    for (std::size_t i = 0; i < n; ++i) if ((*selection)[i].keep) {
        refs[i]->name = names[i];
        refs[i]->SetAppCulled(!(*selection)[i].visible);
    }
    SKSE::log::info("CLAW VR player selected {} body on attached clone", female ? "female" : "male");
}

claw::VRBodyInput vrBodyInput(RE::Actor* actor, const State& state, bool beast, const TargetModelSample* worldModel) {
    if (!REL::Module::IsVR() || actor != RE::PlayerCharacter::GetSingleton()) return {};
    const auto* base = actor->GetActorBase();
    if (!base) return {};
    const bool loaded = actor->Is3DLoaded();
    claw::VRBodyInput actual{currentWorld().enabled.load(), true, beast, static_cast<int>(base->GetSex()),
        state.runtimeSerial, currentWorld().epoch.load(), reinterpret_cast<std::uintptr_t>(actor->GetRace()),
        loaded ? reinterpret_cast<std::uintptr_t>(actor->Get3D(false)) : 0,
        loaded ? reinterpret_cast<std::uintptr_t>(actor->Get3D(true)) : 0};
    actual.actorWeight = base->weight;
    static_assert(claw::vrBipedSlotCount == RE::BIPED_OBJECTS::kTotal);
    if (actual.enabled && beast && loaded) {
        // SKEE VisitBipedNodes traverses these two tables in each view; a fresh
        // part can arrive beneath an unchanged skeleton root. Main-task only.
        for (std::size_t view = 0; view < 2; ++view) {
            const auto biped = actor->GetBiped(view != 0);
            if (!biped) continue;
            const auto offset = view * 2 * claw::vrBipedSlotCount;
            for (std::size_t slot = 0; slot < claw::vrBipedSlotCount; ++slot) {
                actual.partClones[offset + slot] = reinterpret_cast<std::uintptr_t>(biped->objects[slot].partClone.get());
                actual.partClones[offset + claw::vrBipedSlotCount + slot] = reinterpret_cast<std::uintptr_t>(biped->bufferedObjects[slot].partClone.get());
            }
        }
        if (worldModel && reinterpret_cast<std::uintptr_t>(worldModel->root.get()) == actual.thirdRoot)
            for (std::size_t i = 0; i < actual.worldRoles.size(); ++i)
                actual.worldRoles[i] = reinterpret_cast<std::uintptr_t>(worldModel->roles[i].get());
    }
    return actual;
}

// VR player only, main task. Never modify a race, shared resource or a first-person root.
std::atomic<bool> rigActive{}, rigTickPending{};
class VRPlayerRig {
    using Node = RE::NiNode;
    using Pin = RE::NiPointer<Node>;
    using Object = RE::NiAVObject;
    struct Change {
        Pin leaf, parent;
        RE::BSFixedString initial, temporary;
    };
    std::array<Change,22> names{};
    RE::NiTransform clavRest{},wristRest{};
    unsigned slot{};
    bool linked{};
    void restoreAnchor(bool acquisitionFailure){
        if(!linked)return;
        auto& clav=names[0];
        auto& wrist=names[3];
        const bool linkedHere = wrist.leaf->parent == clav.leaf.get() &&
            reciprocalPoseRoute(wrist.leaf.get(),root.get());
        const bool ours = wrist.leaf->name == wrist.temporary && clav.leaf->name == clav.temporary &&
            clav.leaf->parent == clav.parent.get() && reciprocalPoseRoute(clav.leaf.get(),root.get()) &&
            reciprocalPoseRoute(wrist.parent.get(),root.get());
        if (!ours || (!linkedHere && !(acquisitionFailure && !wrist.leaf->parent))) {
            SKSE::log::warn("CLAW rig no longer owns the wrist route. Skipping restore");
            return;
        }
        if(linkedHere)clav.leaf->DetachChild(wrist.leaf.get());
        if(!wrist.leaf->parent){
            wrist.leaf->local=wristRest;
            auto& items=wrist.parent->GetChildren();
            // DetachChild may move the final child into the old wrist slot.
            // Preserve that child, including an optional VR contact receiver.
            if (slot < items.size()) {
                if (items[slot]) wrist.parent->InsertChildAt(slot, wrist.leaf.get());
                else wrist.parent->SetAt(slot, wrist.leaf.get());
            } else wrist.parent->AttachChild(wrist.leaf.get(), false);
        }
        if(clav.leaf->parent==clav.parent.get())clav.leaf->local=clavRest;
        const auto& children = wrist.parent->GetChildren();
        SKSE::log::info("CLAW restored child route {} slot={} original={}",wrist.leaf->parent==wrist.parent.get(),slot,
            slot<children.size() && children[slot].get()==wrist.leaf.get());
        linked=false;
    }
    RE::NiPointer<Object> root, body, first;
    Pin marker, handParent;
    struct Partial {
        Pin node, parent;
        RE::NiTransform old, current;
    };
    std::array<Partial,6> lower{};
    bool spread{};
    std::chrono::steady_clock::time_point idleSince{};
    std::uint64_t cloneGeneration{};
    bool actorFemale{};
    bool refused{};
    void restoreStance(){
        if(!spread) return;
        unsigned n=0;
        for(auto& part:lower){
            if(part.node && part.node->parent==part.parent.get() && part.node->local==part.current &&
                    reciprocalPoseRoute(part.node.get(), root.get())){
                part.node->local=part.old;
                ++n;
            }
            part={};
        }
        SKSE::log::info("CLAW grounded stance restored {}/6",n);
        if(n!=6) refused=true;
        spread=false;
    }
    void stance(RE::PlayerCharacter* p) {
        if (refused || !root) return;
        const bool moving = p->IsMoving() || p->IsSwimming() || p->IsSprinting() || p->IsInMidair() ||
            p->IsSneaking() || p->IsInCombat() || p->IsDead();
        if (moving) {
            idleSince = {};
            restoreStance();
            return;
        }
        if (spread) return;
        const auto now = std::chrono::steady_clock::now();
        if (idleSince == std::chrono::steady_clock::time_point{}) idleSince = now;
        if (now - idleSince < std::chrono::milliseconds(350)) return;
        constexpr std::array sources{"CME L Thigh [LThg]", "CME R Thigh [RThg]", "CME L Foot [Lft ]", "CME R Foot [Rft ]","CME L Knee [LKne]","CME R Knee [RKne]"};
        constexpr std::array parentNames{"NPC L Thigh [LThg]", "NPC R Thigh [LThg]", "NPC L Foot [Lft ]", "NPC R Foot [Lft ]","CME L Calf [LClf]","CME R Calf [RClf]"};
        for(unsigned i=0;i<6;i++){
            auto* parent=find(root.get(),parentNames[i]);
            auto* joint=find(root.get(),sources[i]);
            if(!parent || !joint || joint->parent!=parent || !reciprocalPoseRoute(joint,root.get()) || !(joint->local==RE::NiTransform{})){
                refused=true;
                SKSE::log::warn("CLAW no idle adjustment on {}",sources[i]);return;
            }
            lower[i]={Pin{joint},Pin{parent},joint->local,joint->local};
        }
        // XP32 helper axes, in degrees. VRIK already staggers the right foot.
        // Open the lead knee, bring the rear knee forward and compensate at
        // the hocks. Do not spread the toes by simply scaling the whole pose.
        constexpr float rate = 0.01745329252f;
        constexpr float rv[6][3] = {
            { 8.1961f, 16.9097f,  0.9054f}, {-4.9243f, -6.1694f, -1.6907f}, // thighs
            { 5.9007f,  1.0089f, -0.0123f}, {12.6798f,  4.2542f, -0.1529f}, // feet
            {-10.0571f,-13.5744f, 1.0661f}, {-1.3031f,  4.1964f, -3.7994f}  // knees
        };
        for(unsigned i=0;i<6;i++){
            auto& a=rv[i];
            float r=std::sqrt(a[0]*a[0]+a[1]*a[1]+a[2]*a[2]);
            float x=a[0]/r, y=a[1]/r, z=a[2]/r;
            float c=std::cos(r*rate),sn=std::sin(r*rate),d=1.f-c;
            auto& m=lower[i].current.rotate.entry;
            m[0][0]=c+x*x*d; m[0][1]=x*y*d-z*sn; m[0][2]=x*z*d+y*sn;
            m[1][0]=y*x*d+z*sn; m[1][1]=c+y*y*d; m[1][2]=y*z*d-x*sn;
            m[2][0]=z*x*d-y*sn; m[2][1]=z*y*d+x*sn; m[2][2]=c+z*z*d;
        }
        for(auto& part:lower)part.node->local=part.current;
        SKSE::log::info("CLAW grounded stance applied 6/6");
        spread=true;
    }
    std::uint64_t owner{}, worldEpoch{};
    static bool empty(Node* node) {
        return node && std::ranges::none_of(node->GetChildren(), [](auto& p) { return p.get()!=nullptr; });
    }
    static Node* find(Object* from, const char* name) {
        auto* object = from ? from->GetObjectByName(RE::BSFixedString(name)) : nullptr;
        return object ? object->AsNode() : nullptr;
    }
    static bool knownRig() {
        static const bool ok=[] {
            BCRYPT_ALG_HANDLE provider{};
            if (BCryptOpenAlgorithmProvider(&provider, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0) return false;
            bool result = claw::matchesPhysicsAliasFile(provider,
                "Data/meshes/actors/werewolfbeast/character assets/skeleton.nif",51942,
                "b64b614d06eb854512ef4a9d6b08777fe0f9580f47d495d20db16dabb9fc2dd0");
#if defined(CLAW_VR_RECEIVER_RIG)
            if (!result) result = claw::vr::matchesReceiverRig(provider);
#endif
            BCryptCloseAlgorithmProvider(provider,0);
            return result;
        }();
        return ok;
    }
public:
    void release(bool acquisitionFailure = false) {
        if (!root) return;
        rigActive = false;
        if (vrik) reportView(playerView.release(*vrik));
        restoreStance();
        restoreAnchor(acquisitionFailure);
        unsigned restored{};
        for (auto& change:names) {
            if (change.leaf && change.leaf->name==change.temporary && change.leaf->parent==change.parent.get() &&
                    reciprocalPoseRoute(change.leaf.get(),root.get())) {
                change.leaf->name=change.initial;
                if (change.leaf->name == change.initial) ++restored;
            }
        }
        if (marker && marker->parent==handParent.get() && empty(marker.get()) && marker->name=="SHIELD" &&
                reciprocalPoseRoute(handParent.get(),root.get()))
            handParent->DetachChild(marker.get());
        SKSE::log::info("CLAW player rig released aliases={}/22 markerDetached={}",restored,marker && !marker->parent);
        spdlog::default_logger()->flush();
        *this=VRPlayerRig{};
    }
    bool intact(RE::PlayerCharacter* p) const {
        const auto* data=p->GetVRNodeData();
        if (!data || data->NPCLHnd!=names[3].leaf || data->NPCLClv!=names[0].leaf ||
            !marker || marker->parent!=handParent.get() || marker->name!="SHIELD" ||
            !linked || !empty(marker.get()) || names[3].leaf->parent!=names[0].leaf.get())
            return false;
        for (auto& a:names) {
            if (a.leaf && (a.leaf->name!=a.temporary ||
                (&a!=&names[3] && a.leaf->parent!=a.parent.get()))) return false;
        }
        return reciprocalPoseRoute(body.get(),root.get());
    }
    // The worker posts at most one pending tick. Read the live actor and mutate nodes only here.
    void tick(bool suspend) {
        auto* p = RE::PlayerCharacter::GetSingleton();
        if (!root || !p || worldEpoch != currentWorld().epoch || p->Get3D(false) != root.get() ||
            p->Get3D(true) != first.get() || !p->GetRace() || p->GetRace()->GetFormID()!=0xCDD84 ||
            p->GetActorBase() == nullptr || (p->GetActorBase()->GetSex()==RE::SEX::kFemale)!=actorFemale) {
            release(); return;
        }
        const auto* state = actors().find(0x14);
        if (!state || state->runtimeSerial != owner || state->quarantined ||
            state->suppressed || !state->vrBody) { release(); return; }
        const auto lease = state->vrBody->lease();
        const auto biped = p->GetBiped(false);
        const auto fp = p->GetBiped(true);
        constexpr auto k = RE::BIPED_OBJECTS::kBody;
        if (!lease || lease->generation != cloneGeneration || !biped || !fp || biped == fp ||
            biped->objects[k].partClone.get()!=body.get() || biped->bufferedObjects[k].partClone ||
            fp->objects[k].partClone || fp->bufferedObjects[k].partClone || !intact(p)) {
            release(); return;
        }
        if (vrik) {
            const auto* camera = RE::PlayerCamera::GetSingleton();
            const auto height = camera && camera->cameraRoot ?
                camera->cameraRoot->world.translate.z - p->GetPositionZ() : 0.F;
            reportView(playerView.update(*vrik, suspend || p->IsDead() || p->IsOnMount(), height));
        }
        stance(p);
    }
    void refresh(RE::PlayerCharacter* p, bool wolf, bool female, const TargetModelSample* target,
                 std::uint64_t serial, std::uint64_t generation, std::uint64_t leaseGeneration) {
        if (!wolf || !target || !p || !serial) { release(); return; }
        auto* world=target->root.get();
        auto* fp=p->Get3D(true);
        auto biped=p->GetBiped(false);
        auto* part=biped ? biped->objects[RE::BIPED_OBJECTS::kBody].partClone.get() : nullptr;
        if (root && (root.get()!=world || first.get()!=fp || body.get()!=part ||
                serial!=owner || generation!=worldEpoch || cloneGeneration!=leaseGeneration || actorFemale!=female)) release();
        if (!world || !fp || world==fp || !part || !knownRig()) { release(); return; }
        auto* pref=RE::INIPrefSettingCollection::GetSingleton();
        auto* left=pref ? pref->GetSetting("bLeftHandedMode:VRInput") : nullptr;
        if (!left || left->GetBool() || !GetModuleHandleW(L"VRIK.dll")) { release(); return; }
        auto* data=p->GetVRNodeData();
        std::size_t count{};
        const auto eligible = [&]() {
            if (!data || !data->NPCLHnd || !data->NPCLClv) return false;
            // Independent of CBPC. Require the active player add-on and the exact
            // visible/hide roster in the sole equipped world clone before IK.
            auto* plugin = RE::TESDataHandler::GetSingleton();
            const auto& third=biped->objects[RE::BIPED_OBJECTS::kBody];
            const auto other=p->GetBiped(true);
            const auto* base=p->GetActorBase();
            if (!plugin || !plugin->LookupModByName("vrik.esp") || !plugin->LookupModByName("CLAW - VR Body.esp") || !other || biped==other ||
                p->GetFormID()!=0x14 || !base || base->GetFormID()!=7 || !p->GetRace() ||
                p->GetRace()->GetFormID()!=0xCDD84 || !third.item || !third.addon ||
                third.item->GetFormID()!=0xCDD86 || third.addon->GetFormID()!=0xCDD87 ||
                other->objects[RE::BIPED_OBJECTS::kBody].partClone ||
                other->bufferedObjects[RE::BIPED_OBJECTS::kBody].partClone ||
                biped->bufferedObjects[RE::BIPED_OBJECTS::kBody].partClone ||
                !p->loadedData || p->loadedData->data3D.get()!=world || biped->actorRef.get().get()!=p ||
                p->Get3D(false)!=world || !reciprocalPoseRoute(part,world)) return false;
            const auto* node=part->AsNode();
            if (!node) return false;

            std::array<bool,22> seen{};
            for(const auto& child: node->GetChildren()) {
                if (!child) continue;
                auto* geometry=child->AsGeometry();
                if (!geometry) return false;
                const auto name=boundedPhysicsAliasText(geometry->name.c_str());
                const auto& lookup=claw::playerAliasContactShapes;
                const auto it=std::ranges::find_if(lookup,[&](const auto& spec){
                    return std::ranges::equal(name,spec.name,{},claw::physicsAsciiLower);
                });
                if (it==lookup.end() || seen[it-lookup.begin()] || (female && it->name=="genitals") ||
                    geometry->GetAppCulled() == it->visible ||
                    !claw::samePhysicsAssetPath(physicsAliasBodyTri(geometry),claw::playerAliasContactTri(female))) {
                    return false;
                }
                seen[it-lookup.begin()]=true;
                ++count;
            }
            if (count != (female ? 21u : 22u)) return false;
            return true;
        };
        if (!eligible()) { release(); return; }
        if (root) {
            if (!intact(p)) release();
            return;
        }
        SKSE::log::info("CLAW VR player view validated shapes={}",count);
#if defined(CLAW_TRACE_VR_POSE_ACK)
        for (const auto& child : part->AsNode()->GetChildren()) {
            if (child) SKSE::log::info("CLAW view clone={} shape={} hidden={}",
                leaseGeneration, child->name.c_str(), child->GetAppCulled());
        }
#endif
        static constexpr std::array keys{
            "NPC L Clavicle [LClv]", "NPC L UpperArm [LUar]", "NPC L Forearm [LLar]", "NPC L Hand [LHnd]",
            "NPC L Finger00 [LF00]", "NPC L Finger01 [LF01]", "NPC L Finger02 [LF02]",
            "NPC L Finger10 [LF10]", "NPC L Finger11 [LF11]", "NPC L Finger12 [LF12]",
            "NPC L Finger20 [LF20]", "NPC L Finger21 [LF21]", "NPC L Finger22 [LF22]",
            "NPC L Finger30 [LF30]", "NPC L Finger31 [LF31]", "NPC L Finger32 [LF32]",
            "NPC L Finger40 [LF40]", "NPC L Finger41 [LF41]", "NPC L Finger42 [LF42]",
            "NPC R Thigh [RThg]", "NPC R Calf [RClf]", "NPC R Foot [Rft ]"};
        std::array<Change,keys.size()> changes{};
        for (unsigned i=0;i<keys.size();++i) {
            auto* leaf=find(world,keys[i]);
            if (!leaf) return;
            std::string name(keys[i]);
            auto pos=name.rfind('[')+1;
            name[pos]=i>=19?'L':'R';
            auto* parent=find(world,name.c_str());
            name[pos]='X';
            if (!parent || !empty(leaf) || leaf->parent!=parent || !reciprocalPoseRoute(leaf,world) ||
                    reciprocalPoseRoute(leaf,fp) || find(world,name.c_str())) { SKSE::log::warn("CLAW VR rig refused alias {}",keys[i]); return; }
            changes[i]={Pin{leaf},Pin{parent},leaf->name,RE::BSFixedString(name.c_str())};
        }
        Node* anchor=changes[3].leaf.get();
        if (!anchor || anchor->parent!=changes[3].parent.get() || find(world,"SHIELD") ||
            data->NPCLHnd!=changes[3].leaf || data->NPCLClv!=changes[0].leaf) { SKSE::log::warn("CLAW VR rig refused hand cache"); return; }
        Pin owned{Node::Create()};
        if (!owned) return;
        owned->name=RE::BSFixedString("SHIELD");
        owned->local=RE::NiTransform{};
        anchor->AttachChild(owned.get(),true);
        if (owned->parent!=anchor) return;
        owner=serial; worldEpoch=generation; cloneGeneration=leaseGeneration; actorFemale=female;
        root.reset(world); first.reset(fp); body.reset(part);
        names=changes;
        marker=owned;
        handParent.reset(anchor);
        for (auto& change:names) if (change.leaf) change.leaf->name=change.temporary;
        auto& clav=names[0];
        auto& wrist=names[3];
        auto& kids=wrist.parent->GetChildren();
        while(slot<kids.size() && kids[slot].get()!=anchor)++slot;
        if(slot==kids.size()){release();return;}
        wristRest=anchor->local;clavRest=clav.leaf->local;
        linked=true;
        wrist.parent->DetachChild(anchor);
        if(!anchor->parent)clav.leaf->AttachChild(anchor,true);
        if (find(data->NPCLHnd.get(),"SHIELD")!=marker.get() || anchor->parent!=clav.leaf.get()) {
            release(true); return;
        }
        rigActive = true;
        SKSE::log::info("CLAW player rig applied: actor=14 aliases={} marker={}",std::count_if(names.begin(),names.end(),[](auto& v){return bool(v.leaf);}),find(data->NPCLHnd.get(),"SHIELD")==marker.get());
    }
};
auto& vrPlayerRig=*new VRPlayerRig();
} // namespace

void connectPlayerView() {
    struct Request { void* (*get)(unsigned int){}; } request;
    const auto* bus = SKSE::GetMessagingInterface();
    if (bus && bus->Dispatch(0xF2AFAEE6, &request, sizeof(request), "VRIK") && request.get) {
        vrik = static_cast<VrikSettings*>(request.get(1));
    }
    if (vrik) SKSE::log::info("CLAW VRIK settings API v1 build={}", vrik->getBuildNumber());
    else SKSE::log::warn("CLAW VRIK settings API v1 unavailable, using the current view");
}

void collectPlayerRig() {
    if (vrik && !rigActive) reportView(playerView.release(*vrik));
    if (vrBodyRetention.runtime) {
        const auto* state = actors().find(vrBodyRetention.actor);
        const bool owned = currentWorld().enabled && vrBodyRetention.world == currentWorld().epoch && state &&
            !state->quarantined && state->runtimeSerial == vrBodyRetention.runtime && state->vrBody;
        if (!owned) { vrPlayerRig.release(); vrBodyRetention = {}; } // Main-task-only release of stale graph/clone identities.
    }
}

PlayerView observePlayerBody(RE::Actor* actor, State& state, bool beast) {
    PlayerView view;
    if (REL::Module::IsVR() && actor == RE::PlayerCharacter::GetSingleton()) {
        if (!state.vrBody) state.vrBody = std::make_unique<claw::VRBodyState>();
        if (beast) {
            selectPlayerBody(*actor);
            view.model = sampleTargetModel(actor);
        }
        auto& policy = *state.vrBody;
        const auto graphTransition = policy.observe(vrBodyInput(actor, state, beast, view.model ? &*view.model : nullptr));
        if (graphTransition.changed || vrBodyRetention.runtime != state.runtimeSerial || vrBodyRetention.world != currentWorld().epoch) {
            const auto roots = policy.roots();
            for (std::size_t i = 0; i < vrBodyRetention.graphs.size(); ++i)
                vrBodyRetention.graphs[i].reset(i < roots.count ? reinterpret_cast<RE::NiAVObject*>(roots.identities[i]) : nullptr);
            const auto& parts = policy.parts();
            for (std::size_t i = 0; i < vrBodyRetention.parts.size(); ++i)
                vrBodyRetention.parts[i].reset(reinterpret_cast<RE::NiAVObject*>(parts[i]));
            const auto& worldRoles = policy.input().worldRoles;
            for (std::size_t i = 0; i < vrBodyRetention.worldRoles.size(); ++i)
                vrBodyRetention.worldRoles[i].reset(reinterpret_cast<RE::BSGeometry*>(worldRoles[i]));
            vrBodyRetention.actor = actor->GetFormID();
            vrBodyRetention.runtime = state.runtimeSerial; vrBodyRetention.world = currentWorld().epoch;
        }
        if (graphTransition.reapply) state.dirty = true;
        view.lease = policy.lease();
    } else state.vrBody.reset();
    return view;
}

void refreshPlayerRig(RE::Actor* actor, const State& state, const PlayerView& view,
                      bool beast, bool bindingMismatch, claw::Sex desiredSex) {
    if (REL::Module::IsVR() && actor == RE::PlayerCharacter::GetSingleton()) {
        vrPlayerRig.refresh(RE::PlayerCharacter::GetSingleton(),
            beast && view.lease.has_value() && !bindingMismatch && !state.suppressed,
            desiredSex == claw::Sex::female, view.model ? &*view.model : nullptr,
            state.runtimeSerial, currentWorld().epoch.load(), view.lease ? view.lease->generation : 0);
    }
}

bool currentPlayerBody(RE::Actor* actor, const State& state, const PlayerView& view, const TargetModelSample& sample) {
    return !view.lease || (state.vrBody && state.vrBody->current(*view.lease, vrBodyInput(actor, state, true, &sample)));
}

bool playerRigActive() { return rigActive; }

// Submission from the existing timer only. SKSE can hold the task queue lock during execution.
void queueRigTick() {
    if (!currentWorld().enabled || !currentWorld().tasks || !rigActive || rigTickPending.exchange(true)) return;
    const auto token = currentWorld().epoch.load();
    try {
        currentWorld().tasks->AddTask([token] {
            rigTickPending = false;
            const bool suspend = suspendPlayerView();
            std::lock_guard lock(actors().mutex);
            if (currentWorld().enabled && token == currentWorld().epoch && rigActive) vrPlayerRig.tick(suspend);
        });
    } catch (...) { rigTickPending = false; }
}

} // namespace claw::runtime
