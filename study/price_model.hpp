// Conditional first-share decisions for anonymous displayed quantities.
// This unit never sees an order ID, the outcome label, or a future quote.
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <stdexcept>
#include <string>
#include <utility>

namespace queue_audit {
using Qty = std::int64_t;
constexpr Qty second = 1'000'000'000LL;
constexpr std::array<Qty, 5> widths_ms{1, 10, 100, 1000, 5000};

enum class Event { add, cancel, ordinary, different };
struct Bound {
    bool yes = false, possible = false;
    bool conflict() const { return yes && !possible; }
    bool open() const { return yes != possible; } // includes contradictory implications
    bool wrong(bool y) const { return !open() && yes != y; }
};

struct Bin {
    Qty block = -1, peak = 0, through = 0;
    bool traded = false;

    void finish(Qty pressure, Qty removed) {
        peak = std::max(peak, pressure);
        if (traded)
            through = removed;
        traded = false;
    }
    void advance(Qty period, Qty pressure, Qty removed, bool trade) {
        if (period != block) {
            finish(pressure, removed);
            block = period;
        }
        traded |= trade;
    }
};

// Given a compatible sequence, front is the minimum combined older plus
// residual tag quantity. protected_size is the minimum residual tag.
// Both minima are attained by the same allocation.
struct Feasible {
    Qty front, protected_size;
    bool valid = true;
    void step(Event event, Qty size, Qty depth) {
        if (event == Event::cancel) {
            front = std::max(protected_size, front - size);
        } else if (event == Event::ordinary) {
            front = std::max<Qty>(0, front - size);
            protected_size = std::min(front, protected_size);
        } else if (event == Event::different) {
            front = std::max<Qty>(0, front - size);
            protected_size = std::max<Qty>(0, protected_size - size);
        }
        valid &= front <= depth;
    }
};

enum Method {
    E,
    P,
    guardE,
    guardP,
    minimum_last,
    flagE,
    flagP,
    mixedE,
    mixedP,
    abstainE,
    abstainP,
    method_count
};
constexpr std::array<const char *, method_count> method_names{
    "E",      "P",       "guard_E", "guard_P",   "minimum_last", "flag_E",
    "flag_P", "mixed_E", "mixed_P", "abstain_E", "abstain_P"};
using Decisions = std::array<Bound, method_count>;

// Supplementary tests for native execution messages. An individual execution
// must fit the tag, even when service can occur away from the displayed price.
constexpr std::array<const char *, 6> record_names{
    "unit_NE", "unit_NP", "unit_GE", "unit_GP", "unit_ME", "unit_MP"};
using RecordChoices = std::array<Bound, record_names.size()>;

struct Flow {
    Qty q, s, depth, low_depth;
    Qty trades = 0, ordinary = 0, removed = 0, peak = 0, peak_mixed = 0, through = 0,
        through_ordinary = 0;
    Feasible pure, mixed;
    Qty smallest_ordinary = 0;
    bool fits_special = false, fits_after_clearance = false;
    std::array<Bin, widths_ms.size()> bins{};

    Flow(Qty ahead, Qty size)
        : q(ahead), s(size), depth(q + s), low_depth(depth), pure{q + s, s}, mixed{q + s, s} {
        if (q <= 0 || s < 0)
            throw std::invalid_argument("bad initial queue");
    }
    bool flagged() const { return trades > ordinary; }
    void step(Event event, Qty size, Qty elapsed_ns) {
        if (size <= 0 || elapsed_ns < 0)
            throw std::invalid_argument("bad event");
        const bool trade = event == Event::ordinary || event == Event::different;
        if (s) {
            for (std::size_t i = 0; i < bins.size(); ++i)
                bins[i].advance(elapsed_ns / (widths_ms[i] * 1'000'000), q + s - depth - trades,
                                removed, trade);
        }
        if (event == Event::add)
            depth += size;
        else {
            depth -= size;
            removed += size;
            low_depth = std::min(low_depth, depth);
            if (trade) {
                if (event == Event::ordinary) {
                    if (!smallest_ordinary || size < smallest_ordinary)
                        smallest_ordinary = size;
                    fits_after_clearance |= (size <= s && removed - size >= q);
                } else {
                    fits_special |= (size <= s);
                }
                trades += size;
                through = removed;
                if (event == Event::ordinary) {
                    ordinary += size;
                    through_ordinary = removed;
                }
            }
        }
        if (depth < 0)
            throw std::logic_error("negative depth");
        peak = std::max(peak, q + s - depth - trades);
        peak_mixed = std::max(peak_mixed, q + s - depth - ordinary);
        pure.step(trade ? Event::ordinary : event, size, depth);
        mixed.step(event, size, depth);
    }
    Bound endpoint() const { return {trades > q || depth < s, trades > 0 && removed > q}; }
    Bound path() const { return {trades + peak > q, through > q}; }
    Bound bucket(std::size_t i) const {
        auto b = bins.at(i);
        b.finish(q + s - depth - trades, removed);
        return {trades + b.peak > q, b.through > q};
    }
    // Conservative implications, not a characterization of every possible
    // queue of individual orders. The flag comparison uses just one minimum
    // size (and the price bit). The mixed comparison uses size by price class.
    RecordChoices indivisible(const Decisions &results) const {
        const bool ordinary_fit = smallest_ordinary > 0 && smallest_ordinary <= s;
        const bool any = fits_special || ordinary_fit;
        const bool end = fits_special || (ordinary_fit && removed - smallest_ordinary >= q);
        const bool seq = fits_special || fits_after_clearance;
        return {{{depth < s, any},
                 {low_depth < s, any},
                 {results[flagE].yes, flagged() ? any : end},
                 {results[flagP].yes, flagged() ? any : seq},
                 {results[mixedE].yes, end},
                 {results[mixedP].yes, seq}}};
    }
    Decisions classify() const {
        if (!s)
            throw std::logic_error("mixed rule requires a real tag");
        const Bound ep = endpoint(), op = path();
        const Bound account{depth < s, trades > 0};
        const Bound unknown{false, true};
        const bool z = flagged();
        Decisions out{};
        out[E] = ep;
        out[P] = op;
        out[guardE] = {depth < s, ep.possible};
        out[guardP] = {low_depth < s, op.possible};
        out[minimum_last] = {low_depth < s || trades > q, op.possible};
        out[flagE] = z ? account : ep;
        out[flagP] = z ? account : op;
        out[mixedE] = {ordinary > q || depth < s, z || (ordinary > 0 && removed > q)};
        out[mixedP] = {ordinary + peak_mixed > q, z || through_ordinary > q};
        out[abstainE] = z ? unknown : ep;
        out[abstainP] = z ? unknown : op;
        if ((pure.valid && op.conflict()) || (mixed.valid && out[mixedP].conflict()) ||
            (pure.valid && !mixed.valid) || (ep.yes && !op.yes) || (op.possible && !ep.possible) ||
            (out[mixedP].yes && !op.yes) || (out[mixedE].yes && !out[mixedP].yes))
            throw std::logic_error("inconsistent first-share implications");
        return out;
    }
};
} // namespace queue_audit
