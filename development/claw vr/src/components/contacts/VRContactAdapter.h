#pragma once

#include "VRContacts.h"
#include "ContactBatch.h"
#include "VRContactAssets.h"
#include <RE/Skyrim.h>
#include <SKSE/SKSE.h>

namespace claw::vr {
inline bool hasContactAPI(RE::BSScript::IVirtualMachine& vm) {
    using namespace RE::BSScript;
    using T = TypeInfo::RawType;
    RE::BSTSmartPointer<ObjectTypeInfo> info;
    if (!vm.GetScriptObjectType(RE::BSFixedString{"CBPCPluginScript"}, info) ||
        !info || !info->IsLinkedValid()) return false;
    const auto matches = [&](const char* name, std::initializer_list<T> params) {
        const auto* globals = info->GetGlobalFuncIter();
        if (!globals) return false;
        for (std::uint32_t i = 0; i < info->GetNumGlobalFuncs(); ++i) {
            const auto& fn = globals[i].func;
            if (!fn || fn->GetName() != name) continue;
            if (!fn->GetIsNative() || !fn->GetIsStatic() || !fn->GetReturnType().IsBool() ||
                fn->GetParamCount() != params.size()) return false;
            std::uint32_t index = 0;
            for (const auto expected : params) {
                RE::BSFixedString label;
                TypeInfo type;
                fn->GetParam(index++, label, type);
                if (type.GetUnmangledRawType() != expected) return false;
                if (expected == T::kObject && (!type.GetTypeInfo() ||
                    std::string_view(type.GetTypeInfo()->GetName()) != "Actor")) return false;
            }
            return true;
        }
        return false;
    };
    return matches("DetachCollider", {T::kObject,T::kString,T::kInt,T::kInt,T::kBool}) &&
           matches("AttachColliderSphere", {T::kObject,T::kString,T::kFloatArray,T::kFloat,T::kFloat,T::kInt,T::kBool}) &&
           matches("AttachColliderCapsule", {T::kObject,T::kString,T::kFloatArray,T::kFloat,
                                            T::kFloatArray,T::kFloat,T::kFloat,T::kInt,T::kBool});
}

inline bool providerAvailable() {
    if (!GetModuleHandleW(L"cbp.dll")) return false;
    auto* vm = RE::BSScript::Internal::VirtualMachine::GetSingleton();
    if (!vm) return false;
    static const bool accepted = [vm] {
        if (!hasContactAPI(*vm)) {
            SKSE::log::warn("CLAW VR contacts disabled: incompatible CBPCPluginScript API");
            return false;
        }
        struct Hash {
            BCRYPT_ALG_HANDLE handle{};
            ~Hash() { if (handle) BCryptCloseAlgorithmProvider(handle, 0); }
        } hash;
        if (BCryptOpenAlgorithmProvider(&hash.handle, BCRYPT_SHA256_ALGORITHM, nullptr, 0) < 0) return false;
        for (const auto& pin : pins) {
            // Older generated layouts include provider files. Only pin CLAW assets.
            const std::string_view path{pin.path};
            if (!path.starts_with("Meshes/") && !path.ends_with("_CLAWVRContacts.txt")) continue;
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
