#pragma once
namespace morph_matrix {
inline namespace v1 {
static_assert(interfaceVersion == 1);

constexpr double bounded(double value, double low, double high) noexcept {
    return value < low ? low : value > high ? high : value;
}

constexpr double transform(double input, unsigned function, unsigned exponent, double constant) noexcept {
    switch (function) {
    case 0: return input;
    case 1: return input > 0.0 ? input : 0.0;
    case 2: return input < 0.0 ? -input : 0.0;
    case 3: {
        const double t = bounded(input, 0.0, 1.0);
        return (t * t) * (3.0 - 2.0 * t);
    }
    case 4: {
        const double t = bounded(input < 0.0 ? -input : input, 0.0, 1.0);
        double result = t;
        for (unsigned i = 1; i < exponent; ++i) result *= t;
        return input < 0.0 ? -result : result;
    }
    case 5: return constant;
    }
    return 0.0; // Function and exponent validated by the product's input schema.
}

constexpr double contribution(double input, double gain, unsigned function,
                              unsigned exponent, double constant) noexcept {
    return transform(input, function, exponent, constant) * gain;
}

// Separate negative and positive gains describe independent endpoints at -1/+1.
constexpr double endpointContribution(double input, double below, double above) noexcept {
    return input < 0.0 ? contribution(input, below, 2) : contribution(input, above);
}

// A generic two-endpoint response: clamp only the source magnitude, apply the
// existing smoothstep polynomial, then choose the independent signed coefficient.
// Finite source validation/precision remains the evaluator policy. ±0 is neutral +0.
constexpr double endpointSmoothstepContribution(double input, double below, double above) noexcept {
    if (input == 0.0) return 0.0;
    return contribution(input < 0.0 ? -input : input, input < 0.0 ? below : above, 3);
}

namespace detail {
constexpr double magnitude(double value) noexcept { return value < 0.0 ? -value : value; }
constexpr bool finite(double value) noexcept {
    return value >= -1.7976931348623157e308 && value <= 1.7976931348623157e308;
}
inline bool parameter(double& value, Precision precision) noexcept {
    if (precision == Precision::binary64) return finite(value);
    // Reject NaN and out-of-range inputs before the narrowing conversion.
    constexpr double limit = 3.40282346638528859812e38;
    if (!(value >= -limit && value <= limit)) return false;
    value = static_cast<double>(static_cast<float>(value));
    return true;
}
inline bool edgeParameters(Edge& edge, Precision precision) noexcept {
    return edge.function <= signedEndpointSmoothstep &&
        (edge.function == 4 ? edge.exponent >= 1 && edge.exponent <= 8 : edge.exponent == 2) &&
        parameter(edge.gain, precision) && parameter(edge.constant, precision) &&
        parameter(edge.negativeGain, precision) &&
        (edge.function == 5 || edge.constant == 0.0) &&
        (edge.function == 6 || edge.function == signedEndpointSmoothstep || edge.negativeGain == 0.0);
}
inline bool targetParameters(Target& target, Precision precision) noexcept {
    return parameter(target.minimum, precision) && parameter(target.maximum, precision) &&
        parameter(target.scale, precision) && target.minimum <= target.maximum;
}
inline bool active(Edge& edge, const NumericPolicy& policy) noexcept {
    if (!policy.omitSmallGains) return true;
    const bool positive = magnitude(edge.gain) > policy.gainCutoff;
    if (edge.function != 6 && edge.function != signedEndpointSmoothstep) return positive;
    const bool negative = magnitude(edge.negativeGain) > policy.gainCutoff;
    if (!positive) edge.gain = 0.0;
    if (!negative) edge.negativeGain = 0.0;
    return positive || negative;
}
inline double edgeContribution(double input, const Edge& edge) noexcept {
    if (edge.function == 6) return endpointContribution(input, edge.negativeGain, edge.gain);
    if (edge.function == signedEndpointSmoothstep) return endpointSmoothstepContribution(input, edge.negativeGain, edge.gain);
    return contribution(input, edge.gain, edge.function, edge.exponent, edge.constant);
}

inline void measure(Workspace& work, double term) noexcept {
    if (magnitude(term) > work.scale) work.scale = magnitude(term);
}

inline void accumulate(Workspace& work, double term) noexcept {
    const double x = term / work.scale, next = work.sum + x;
    work.compensation += magnitude(work.sum) >= magnitude(x) ?
        (work.sum - next) + x : (x - next) + work.sum;
    work.sum = next;
}

inline double expand(double sum, double scale, double minimum, double maximum) noexcept {
    if (sum <= minimum / scale) return minimum;
    if (sum >= maximum / scale) return maximum;
    return bounded(sum * scale, minimum, maximum);
}

} // namespace detail

template<class Terms>
double compensatedProjection(const Terms& terms, double minimum, double maximum) noexcept {
    Workspace work{};
    for (double term : terms) detail::measure(work, term);
    if (work.scale == 0.0) return bounded(0.0, minimum, maximum);
    for (double term : terms) detail::accumulate(work, term);
    return detail::expand(work.sum + work.compensation, work.scale, minimum, maximum);
}

template<class InputAt, class EdgeAt, class TargetAt, class WriteOutput>
EvaluationStatus evaluate(size_t inputCount, size_t edgeCount, size_t targetCount,
    InputAt inputAt, EdgeAt edgeAt, TargetAt targetAt, Workspace* work,
    NumericPolicy policy, WriteOutput writeOutput, double* rawSums) noexcept {
    if ((!work && targetCount) || (edgeCount && !targetCount) ||
        (policy.reduction != Reduction::ordered && policy.reduction != Reduction::scaledCompensated) ||
        (policy.parameters != Precision::binary64 && policy.parameters != Precision::binary32) ||
        (policy.result != Precision::binary64 && policy.result != Precision::binary32) ||
        !detail::parameter(policy.gainCutoff, policy.parameters) || policy.gainCutoff < 0.0)
        return EvaluationStatus::invalid;
    for (size_t index = 0; index < inputCount; ++index) {
        double value = inputAt(index);
        if (!detail::parameter(value, policy.parameters)) return EvaluationStatus::invalid;
    }
    // Only validated, stable snapshot values reach this accessor.
    const auto source = [&](const Edge& edge) noexcept -> double {
        if (edge.function == 5) return 0.0;
        const double x = inputAt(edge.input);
        return policy.parameters == Precision::binary32 ? static_cast<double>(static_cast<float>(x)) : x;
    };
    for (size_t index = 0; index < targetCount; ++index) {
        Target target = targetAt(index);
        if (!detail::targetParameters(target, policy.parameters)) return EvaluationStatus::invalid;
        work[index] = {};
    }
    for (size_t index = 0; index < edgeCount; ++index) {
        Edge edge = edgeAt(index);
        if ((edge.function != 5 && edge.input >= inputCount) || edge.target >= targetCount ||
            !detail::edgeParameters(edge, policy.parameters)) return EvaluationStatus::invalid;
        if (!detail::active(edge, policy)) continue;
        const double term = detail::edgeContribution(source(edge), edge);
        if (!detail::finite(term)) return EvaluationStatus::arithmetic;
        auto& current = work[edge.target];
        if (policy.reduction == Reduction::ordered) {
            current.sum += term;
            if (!detail::finite(current.sum)) return EvaluationStatus::arithmetic;
        } else detail::measure(current, term);
    }
    if (policy.reduction == Reduction::scaledCompensated) {
        for (size_t index = 0; index < edgeCount; ++index) {
            Edge edge = edgeAt(index);
            // Accessors are stable; these are the parameters validated above.
            if (policy.parameters == Precision::binary32) detail::edgeParameters(edge, policy.parameters);
            if (!detail::active(edge, policy) || work[edge.target].scale == 0.0) continue;
            auto& current = work[edge.target];
            detail::accumulate(current, detail::edgeContribution(source(edge), edge));
            if (!detail::finite(current.sum) || !detail::finite(current.compensation))
                return EvaluationStatus::arithmetic;
        }
    }
    for (size_t index = 0; index < targetCount; ++index) {
        Target target = targetAt(index);
        if (policy.parameters == Precision::binary32) detail::targetParameters(target, policy.parameters);
        auto& current = work[index];
        if (policy.reduction == Reduction::ordered || current.scale == 0.0) {
            current.rawSum = current.sum;
            current.value = bounded(current.sum, target.minimum, target.maximum);
        } else {
            current.sum += current.compensation;
            if (!detail::finite(current.sum)) return EvaluationStatus::arithmetic;
            if (rawSums) {
                current.rawSum = current.sum * current.scale;
                if (!detail::finite(current.rawSum)) return EvaluationStatus::arithmetic;
            }
            current.value = detail::expand(current.sum, current.scale, target.minimum, target.maximum);
        }
        current.value *= target.scale;
        if (!detail::parameter(current.value, policy.result)) return EvaluationStatus::arithmetic;
    }
    for (size_t index = 0; index < targetCount; ++index) {
        if (rawSums) rawSums[index] = work[index].rawSum;
        writeOutput(index, work[index].value);
    }
    return EvaluationStatus::ok;
}
} // namespace v1
} // namespace morph_matrix
