// Unrestricted priority, but each debit attributed to the selected order must
// belong to it in full. The rest of the level remains pooled. Enforce the
// selected order's balance even after the first partial reduction.
#pragma once
#include "withdrawal.hpp"
#include <vector>
namespace withdraw {
constexpr std::array<Method, 6> recorded{Hidden, Status, OneSecond, HundredMs, OneMs, Exact};
using Identified = std::array<Range, recorded.size()>;
namespace indiv {
using Word = std::uint64_t;
using Set = std::vector<Word>;
inline Word bit(Qty j) { return Word(1) << (j % 64); }
inline bool has(const Set &x, Qty j) { return (x[j / 64] & bit(j)) != 0; }
inline void set_one(Set &x, Qty j) { x[j / 64] |= bit(j); }
inline void cap(Set &x, Qty b) {
    if (std::size_t(b / 64) >= x.size())
        return;
    x[b / 64] &= ~Word(0) >> (63 - b % 64);
    std::fill(x.begin() + b / 64 + 1, x.end(), Word(0));
}
inline void execute(Set &x, Qty d) {
    const auto blocks = std::size_t(d / 64);
    int s = int(d % 64);
    for (std::size_t p = blocks; p < x.size(); ++p) {
        auto v = x[p] >> s;
        if (s && p + 1 < x.size())
            v |= x[p + 1] << (64 - s);
        x[p - blocks] |= v;
    }
}
// Compute the predecessor set, unioning the shifted suffix with the suffix.
// If this is a possible first reduction, intersect the shift with the saved
// forward set BEFORE the reduction to extract compatible original outcomes.
inline Range undo(Set &x, Qty d, Qty size, bool partial, const Word *before) {
    int s = int(d % 64);
    Qty a = d / 64;
    Range fills;
    for (Qty p = Qty(x.size()) - 1; p >= a; --p) {
        Word v = x[p - a] << s;
        if (s && p > a)
            v |= x[p - a - 1] >> (64 - s);
        if (partial && p == a)
            v &= ~bit(d);
        if (before) {
            auto y = before[p] & v;
            if (y)
                fills.include({size - 64 * p - (63 - __builtin_clzll(y)),
                               size - 64 * p - __builtin_ctzll(y)});
        }
        x[p] |= v;
    }
    return fills;
}
inline Range report(const Set &x, Qty size) {
    Range f;
    for (std::size_t j = 0; j < x.size(); ++j)
        if (x[j])
            f.include({size - 64 * Qty(j) - (63 - __builtin_clzll(x[j])),
                       size - 64 * Qty(j) - __builtin_ctzll(x[j])});
    return f;
}
} // namespace indiv

// flow(j) exposes only event, size and time since submission.
struct Change {
    Action event;
    Qty size, time;
};
template <class Reader>
inline Identified individual(Qty ahead, Qty size, Qty count, Reader flow, Signal signal,
                             bool strict_partial) {
    using namespace indiv;
    Identified out;
    auto include = [&](Range f, Qty j, Qty t) {
        out[0].include(f);
        if (!signal.observed())
            return;
        out[1].include(f);
        if (t / second == signal.elapsed / second)
            out[2].include(f);
        if (t / (second / 10) == signal.elapsed / (second / 10))
            out[3].include(f);
        if (t / (second / 1000) == signal.elapsed / (second / 1000))
            out[4].include(f);
        if (j == signal.index)
            out[5].include(f);
    };
    Qty depth = ahead + size;
    Set current(size / 64 + 1, 0), saved;
    set_one(current, size);
    for (Qty j = 0; j < count; ++j) {
        auto [event, d, t] = flow(j);
        if (event == Action::Add) {
            depth += d;
            continue;
        }
        depth -= d;
        require(depth >= 0 && d > 0, "individual history");
        if (d <= size) {
            if (trade(event))
                execute(current, d);
            else if (event == Action::Retire) {
                if (has(current, d))
                    include({size - d, size - d}, j, t);
            } else
                saved.insert(saved.end(), current.begin(), current.end());
        }
        // A protected tag can never be larger than outstanding depth.
        if (depth < size)
            cap(current, depth);
    }
    auto kept = report(current, size);
    out[0].include(kept);
    if (!signal.observed())
        std::fill(out.begin() + 1, out.end(), kept);
    // No future restrictions apply to a retired tag, so only reductions
    // with potentially positive residuals require this suffix pass.
    std::fill(current.begin(), current.end(), ~Word(0));
    cap(current, std::min(depth, size));
    for (Qty j = count - 1; j >= 0 && !saved.empty(); --j) {
        auto [event, d, t] = flow(j);
        if (event == Action::Add) {
            depth -= d;
            if (depth < size)
                cap(current, depth);
            continue;
        }
        depth += d;
        if (d > size)
            continue;
        if (event == Action::Retire)
            set_one(current, d); // zero always works later
        else if (trade(event))
            undo(current, d, size, false, nullptr);
        else {
            auto n = saved.size() - current.size();
            include(undo(current, d, size, strict_partial, saved.data() + n), j, t);
            saved.resize(n);
        }
        // Bits above size can never shift back into the domain, but keep
        // the stored set itself exact.
        cap(current, std::min(size, depth));
    }
    require(saved.empty(), "unmatched prefix");
    return out;
}
} // namespace withdraw
