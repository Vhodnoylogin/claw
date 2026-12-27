#pragma once
#include <stddef.h>

// Engine-independent projection primitives. No allocation, runtime or standard
// library calls: used by both native mods and freestanding WASM consumers.
namespace morph_matrix {
inline namespace v1 {
inline constexpr unsigned interfaceVersion = 1;
inline constexpr unsigned signedEndpointSmoothstep = 7;

constexpr double bounded(double value, double low, double high) noexcept;
constexpr double transform(double input, unsigned function, unsigned exponent, double constant) noexcept;
constexpr double contribution(double input, double gain, unsigned function = 0,
                              unsigned exponent = 2, double constant = 0.0) noexcept;
constexpr double endpointContribution(double input, double below, double above) noexcept;
constexpr double endpointSmoothstepContribution(double input, double below, double above) noexcept;

// Names are opaque to the numerical layer. Callers bind their named input and
// output vectors to these indices; accessors avoid copying existing rule arrays.
enum class Reduction { ordered, scaledCompensated };
enum class Precision { binary64, binary32 };
enum class EvaluationStatus { ok, invalid, arithmetic };

struct NumericPolicy {
    Reduction reduction{Reduction::ordered};
    Precision parameters{Precision::binary64}, result{Precision::binary64};
    bool omitSmallGains{false};
    double gainCutoff{};
};
struct Edge {
    size_t input{}, target{};
    unsigned function{}, exponent{2};
    double gain{}, constant{}, negativeGain{};
    // Functions 0..5 have linear, positive, negative, smoothstep, power, constant semantics. Function 6 describes
    // signed endpoints: negativeGain below zero, gain at and above zero. Function 7
    // (signedEndpointSmoothstep) applies the same endpoint coefficients to a
    // smoothstep of clamp(abs(input), 0, 1); exponent=2 and constant=0 are canonical.
};
struct Target {
    double minimum{}, maximum{1.0}, scale{1.0};
};
struct Workspace {
    double sum{}, compensation{}, scale{}, value{}, rawSum{};
};

// Scaling before addition keeps opposing terms representable until clamping.
template<class Terms>
double compensatedProjection(const Terms& terms, double minimum, double maximum) noexcept;

// One evaluator for a sparse numeric input vector and output vector. Accessors
// must be stable, nonthrowing, and free of external effects. work has targetCount
// elements; it and optional rawSums must not overlap inputs/rules/outputs. Output
// callbacks only publish local numeric results and must not call an engine.
//
// O(inputCount + edgeCount + targetCount), no allocation or library/runtime calls.
// All validation and arithmetic finish before any output callback/rawSums write.
// Workspace/results are unavailable after an error. Ordered reduction rejects
// intermediate overflow. Scaled compensated reduction clamps before expanding
// a possibly unrepresentable sum; requesting rawSums additionally requires that
// sum to be representable. An empty matrix is valid, including zero outputs.
template<class InputAt, class EdgeAt, class TargetAt, class WriteOutput>
EvaluationStatus evaluate(size_t inputCount, size_t edgeCount, size_t targetCount,
    InputAt inputAt, EdgeAt edgeAt, TargetAt targetAt, Workspace* work,
    NumericPolicy policy, WriteOutput writeOutput, double* rawSums = nullptr) noexcept;
} // namespace v1
} // namespace morph_matrix

// Definitions must be visible when a caller instantiates its typed accessors.
// Consumers pin these declarations and rebuild against a compatible implementation.
#include "../src/Projection.inl"
