#pragma once

#include "VRContacts.h"
#include "ContactBatch.h"
#include "VRContactAssets.h"
#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>

namespace claw::vr {
inline bool providerAvailable() {
    const auto module = GetModuleHandleW(L"cbp.dll");
    if (!module) return false;
    // MO2 resolves Data to the effective files. Verify the loaded DLL as well
    // as its VFS path. Reloading a mod mid-process is not a supported profile.
    static const bool accepted = [module] {
        struct Hash {
            BCRYPT_ALG_HANDLE handle{};
            ~Hash() { if (handle) BCryptCloseAlgorithmProvider(handle, 0); }
        } hash;
        std::array<wchar_t, 32768> path{};
        const auto size = GetModuleFileNameW(module, path.data(), static_cast<DWORD>(path.size()));
        if (!size || size >= path.size() ||
            BCryptOpenAlgorithmProvider(&hash.handle, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0) return false;
        // Both VR builds use the same Papyrus and receiver configuration.
        // Require the loaded image and the virtual file to match the SAME build.
        constexpr ContactAssetPin vr173{"SKSE/Plugins/cbp.dll",
            "65e12863455707bbaa61eba267fda0818de476a0c5cfcbb30927c4029f906b24", 1174016};
        const auto matchesProvider = [&](const ContactAssetPin& pin) {
            return matchesPhysicsAliasFile(hash.handle, path.data(), pin.size, pin.digest) &&
                   matchesPhysicsAliasFile(hash.handle, std::filesystem::path("Data") / pin.path, pin.size, pin.digest);
        };
        if (!matchesProvider(pins[0]) && !matchesProvider(vr173)) return false;
        for (const auto& pin : pins) {
            if (&pin == &pins[0]) continue;
            if (!matchesPhysicsAliasFile(hash.handle, std::filesystem::path("Data") / pin.path, pin.size, pin.digest)) {
                SKSE::log::warn("CLAW VR contacts disabled: unsupported input {}", pin.path);
                return false;
            }
        }
        SKSE::log::info("CLAW VR contacts verified CBPC, receiver and world asset inputs");
        return true;
    }();
    return accepted;
}

struct ProviderCall {
    RE::BSFixedString node;
    std::int32_t slot;
    physics::Capsule capsule;
};

class ProviderReply final : public RE::BSScript::IStackCallbackFunctor {
public:
    ProviderReply(std::shared_ptr<ContactBatch> batch, std::size_t index) :
        batch_(std::move(batch)), index_(index) {}
    ~ProviderReply() override { batch_->finish(index_, ContactBatch::unknown); }
    void SetObject(const RE::BSTSmartPointer<RE::BSScript::Object>&) override {}
    void operator()(RE::BSScript::Variable value) override {
        batch_->finish(index_, value.IsBool() ? static_cast<int>(value.GetBool()) : ContactBatch::invalidReply);
    }
private:
    std::shared_ptr<ContactBatch> batch_;
    std::size_t index_;
};

// Use exactly the public CBPCPluginScript interface. No provider internals or
// engine pointers are accessed from callbacks. The VM schedules every call.
inline bool submit(RE::BSScript::IVirtualMachine& vm, RE::Actor* actor, const ProviderCall& call,
        bool append, RE::BSTSmartPointer<RE::BSScript::IStackCallbackFunctor>& reply) {
    const RE::BSFixedString script{"CBPCPluginScript"};
    const auto invoke = [&](const char* name, auto... args) {
        return vm.DispatchStaticCall(script, RE::BSFixedString{name},
            RE::MakeFunctionArguments(static_cast<RE::Actor*>(actor), RE::BSFixedString(call.node),
                std::move(args)..., std::int32_t{0x434C0000 + call.slot}, true), reply);
    };
    const bool sphere = call.slot == 20;
    if (!append) return invoke("DetachCollider", sphere ? 0 : 1);
    const auto point = [](const physics::Vec3& p) {
        return std::vector<float>{static_cast<float>(p[0]), static_cast<float>(p[1]), static_cast<float>(p[2])};
    };
    const auto radius = static_cast<float>(call.capsule.radius);
    if (sphere) return invoke("AttachColliderSphere", point(call.capsule.p1), radius, 0.0F);
    return invoke("AttachColliderCapsule", point(call.capsule.p1), radius, point(call.capsule.p2), radius, 0.0F);
}

inline void sendCalls(RE::BSScript::IVirtualMachine& vm, RE::Actor* actor,
        const std::shared_ptr<ContactBatch>& batch, std::span<const ProviderCall> calls, bool append) {
    for (std::size_t i = 0; i < calls.size(); ++i) {
        try {
            RE::BSTSmartPointer<RE::BSScript::IStackCallbackFunctor> reply{new ProviderReply(batch, i)};
            if (!submit(vm, actor, calls[i], append, reply)) batch->finish(i, ContactBatch::dispatchFailed);
        } catch (const std::exception&) {
            batch->finish(i, ContactBatch::sendError);
        }
    }
}

// The graph holds the owning shapes, skin instances, skeleton and leaf nodes.
// Transform addresses are compared on the main task only. Workers receive copies.
template<class Graph, class Attached>
bool resolveFrames(Graph& graph, const physics::CompiledPosedVRSupport& pose, RE::NiAVObject* root,
        Attached attached, std::string_view& rejected) {
    graph.frames.reserve(pose.frames.size());
    for (std::size_t i = 0; i < pose.frames.size(); ++i) {
        const auto& field = pose.frames[i];
        rejected = pose.bones[i];
        const RE::BSFixedString name{field.name.data()};
        if (field.receiver()) {
            auto* node = root->GetObjectByName(RE::BSFixedString{pose.bones[i].data()});
            if (!node || !node->parent || node->parent->name != name ||
                root->GetObjectByName(name) != node->parent || !attached(node, root)) return false;
            graph.bones[i].reset(node);
            graph.frames.push_back(&node->world);
            continue;
        }
        const auto shape = static_cast<std::size_t>(field.shape);
        const auto slot = static_cast<std::size_t>(field.index);
        if (shape >= graph.skins.size() || shape >= pose.shapes.size()) return false;
        auto& skin = *graph.skins[shape];
        if (!skin.boneWorldTransforms || skin.numMatrices != pose.shapes[shape].bones ||
            slot >= skin.numMatrices || !skin.boneWorldTransforms[slot] ||
            !attached(skin.rootParent, root)) return false;
        // Skyrim may use an indexed CPU transform without exposing a palette
        // NiAVObject (notably ears). Never replace that transform with a lookup.
        auto* bone = skin.bones[slot];
        if (bone && (bone->name != name || !attached(bone, root))) return false;
        graph.bones[i].reset(bone);
        graph.frames.push_back(skin.boneWorldTransforms[slot]);
    }
    return true;
}
} // namespace claw::vr
