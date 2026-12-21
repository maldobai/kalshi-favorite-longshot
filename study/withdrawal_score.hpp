// Observer outputs are calculated before the private identity labels and
// valuation marks are passed to these scoring functions.
#pragma once
#include "withdrawal.hpp"
#include "withdrawal_disclosure.hpp"
#include <array>
#include <iostream>
#include <string>
#include <vector>
namespace withdraw {
using std::array;
using std::max;
using std::min;
using std::string;
struct Update {
    Qty t, serial, size, cost; // signed price concession per share in $0.0001
    Action event;
};
enum Stop { Full, Vanished, Outside, Halt, Close, Stops };
constexpr array<const char *, Stops> endings{"full", "depletion", "exit", "interrupt", "close"};
enum Sample { Primary, Legacy, Adds, Spaced, Samples };
constexpr array<const char *, Samples> sample_name{"primary", "legacy", "adds", "spaced"};
enum Source { New, PreviousBest, SamePrice, Temporary, Sources };
constexpr array<const char *, Sources> source_name{"add", "prior_best", "same_price",
                                                   "intermediate"};
struct Truth {
    Qty size = 0, filled = 0, concession = 0;
    Signal signal;
    bool full_withdrawal = false;
    Qty withdrawal_amount = 0;
    bool before_exception = false;
    bool self_exception = false, other_exception = false;
};
// Actual recipient fields are needed here only to grade the labels and
// to construct the specifically disclosed signal. They never enter Frontier.
inline Truth grade(const Update *begin, const Update *end, Qty start, Qty ref, Qty size) {
    Truth result;
    result.size = size;
    for (auto p = begin; p != end; ++p) {
        bool own = p->serial == ref;
        if (own && reduction(p->event)) {
            result.signal = {p - begin, p->t - start};
            result.full_withdrawal = p->event == Action::Retire;
            result.withdrawal_amount = p->size;
            require(result.filled + p->size <= size, "tag overdrawn");
            if (result.full_withdrawal)
                require(result.filled + p->size == size, "retirement balance");
            break;
        }
        if (p->event == Action::Other) {
            result.before_exception = true;
            if (own)
                result.self_exception = true;
            else
                result.other_exception = true;
        }
        if (own && trade(p->event)) {
            result.filled += p->size;
            result.concession += p->cost * p->size;
        }
    }
    require(result.filled <= size, "fill exceeds inserted size");
    return result;
}
struct Mark {
    bool available;
    Qty price; // initial dollars * 10^4
    Qty unit;  // buy midpoint minus price or sell price minus midpoint, * 2*10^4
};
struct Envelope {
    Qty other = 0, positive = 0, negative = 0;
    void include(const Update &e) {
        if (e.event != Action::Other)
            return;
        other += e.size;
        positive = max(e.cost, positive);
        negative = max(-e.cost, negative);
    }
    // Conservatively allow any compatible quantity to pay a price
    // concession on up to the observed exceptional volume. This need
    // not be jointly sharp with the timing constraints or across tags.
    std::pair<Qty, Qty> mark(Qty per, Range x) const {
        Qty lower = inf, upper = -inf;
        for (Qty n : {x.low, x.high, std::clamp(other, x.low, x.high)}) {
            lower = min(lower, per * n - 2 * positive * min(n, other));
            upper = max(upper, per * n + 2 * negative * min(n, other));
        }
        return {lower, upper};
    }
};
inline Range safe(Range x, Qty s) {
    if (!x.valid())
        return {0, s};
    require(0 <= x.low && x.high <= s, "invalid bounds");
    return x;
}
inline int decision(Range x) { return !x.valid() ? -1 : x.low > 0 ? 1 : x.high == 0 ? 0 : -1; }
inline void accumulate(Qty &dest, Qty amount) {
    require(!__builtin_add_overflow(dest, amount, &dest), "cell overflow");
}
struct Count {
    Qty n = 0, shares = 0, hits = 0, filled = 0, low = 0, high = 0, invalid = 0, wrong_qty = 0,
        exact_qty = 0;
    Qty open = 0, open_hits = 0, fp = 0, fn = 0;
    Qty marked = 0, marked_shares = 0, notional = 0, marked_filled = 0, marked_low = 0,
        marked_high = 0;
    Qty actual = 0, execution = 0, left = 0, right = 0, rebate_left = 0, rebate_right = 0,
        price_left = 0, price_right = 0;
    Qty mark_miss = 0, price_miss = 0, fraction_width = 0;
    void record(Range raw, const Truth &y, Mark mark, const Envelope &flow) {
        const Qty s = y.size, f = y.filled;
        invalid += !raw.valid();
        auto b = safe(raw, s);
        int sign = decision(b);
        // Equal-order width: one billion units per share fraction, rounded once.
        fraction_width += Qty((__int128(b.high - b.low) * 1'000'000'000 + s / 2) / s);
        ++n;
        shares += s;
        hits += (f > 0);
        filled += f;
        low += b.low;
        high += b.high;
        wrong_qty += f < b.low || b.high < f;
        exact_qty += b.low == b.high;
        open += sign < 0;
        open_hits += sign < 0 && f > 0;
        fp += sign == 1 && f == 0;
        fn += sign == 0 && f > 0;
        if (!mark.available)
            return;
        ++marked;
        marked_shares += s;
        accumulate(notional, s * mark.price);
        marked_filled += f;
        marked_low += b.low;
        marked_high += b.high;
        const Qty u = mark.unit;
        const Qty real = f * u, paid = real - 2 * y.concession;
        accumulate(actual, real);
        accumulate(execution, paid);
        const Qty lo = min(u * b.low, u * b.high), hi = max(u * b.low, u * b.high);
        accumulate(left, lo);
        accumulate(right, hi);
        mark_miss += real < lo || real > hi;
        // 0.30 cents/share = $0.003 = 60 half-ticks.
        accumulate(rebate_left, min((u + 60) * b.low, (u + 60) * b.high));
        accumulate(rebate_right, max((u + 60) * b.low, (u + 60) * b.high));
        auto bounds = flow.mark(u, b);
        accumulate(price_left, bounds.first);
        accumulate(price_right, bounds.second);
        price_miss += paid < bounds.first || paid > bounds.second;
    }
    static void header(std::ostream &f) {
        f << "n,shares,hits,filled,low,high,invalid,wrong_qty,point_qty,open,open_hits,fp,fn,"
             "marked,marked_shares,notional,marked_filled,marked_low,marked_high,"
             "actual,execution,left,right,credit_left,credit_right,price_left,price_right,mark_"
             "miss,price_miss,fraction_width\n";
    }
    void write(std::ostream &o) const {
        o << n;
        for (auto v : {shares,        hits,          filled,      low,
                       high,          invalid,       wrong_qty,   exact_qty,
                       open,          open_hits,     fp,          fn,
                       marked,        marked_shares, notional,    marked_filled,
                       marked_low,    marked_high,   actual,      execution,
                       left,          right,         rebate_left, rebate_right,
                       price_left,    price_right,   mark_miss,   price_miss,
                       fraction_width})
            o << ',' << v;
        o << '\n';
    }
};
enum Contrast {
    NoLink,
    Cropped,
    Receipt,
    StatusPath,
    OrderOnly,
    Refine,
    Priority,
    SequenceOnly,
    Comparisons
};
constexpr array<const char *, Comparisons> pairs{
    "unlinked_flag",  "cropped_flag", "receipt_flag",    "status_order",
    "unlinked_mixed", "add_second",   "impose_priority", "sequence_unrestricted"};
struct Pair {
    Qty n = 0, hits = 0, start_open = 0, end_open = 0, start_wrong = 0, end_wrong = 0;
    Qty new_yes = 0, new_no = 0, new_wrong = 0, reopened = 0, flipped = 0;
    Qty covered_by_free = 0;
    void record(Range a, Range b, bool hit, Range simpler) {
        int x = decision(a), y = decision(b);
        ++n;
        hits += hit;
        start_open += x < 0;
        end_open += y < 0;
        start_wrong += x >= 0 && x != int(hit);
        end_wrong += y >= 0 && y != int(hit);
        if (x < 0 && y >= 0) {
            new_yes += y == 1 && hit;
            new_no += y == 0 && !hit;
            new_wrong += y != int(hit);
            covered_by_free += y == int(hit) && decision(simpler) == y;
        }
        reopened += x >= 0 && y < 0;
        flipped += x >= 0 && y >= 0 && x != y;
    }
    void write(std::ostream &f) const {
        for (auto v : {n, hits, start_open, end_open, start_wrong, end_wrong, new_yes, new_no,
                       new_wrong, reopened, flipped, covered_by_free})
            f << ',' << v;
        f << '\n';
    }
};
struct Fold {
    array<array<Count, MethodCount>, 2> cells{};
    array<Pair, Comparisons> paired{};
    void record(const Grid &free, const Grid &mix, const Truth &y, Mark mark, const Envelope &all,
                const Envelope &crop) {
        for (int j = 0; j < MethodCount; j++) {
            const auto &view = j == Crop || j == CropTotal ? crop : all;
            cells[0][j].record(free[j], y, mark, view);
            cells[1][j].record(mix[j], y, mark, view);
        }
        const bool hit = y.filled > 0;
        const auto old_a = crop.other ? free[CropTotal] : mix[CropTotal];
        const auto old_b = crop.other ? free[CropTotal] : mix[Crop];
        const auto all_a = all.other ? free[Total] : mix[Total];
        const auto all_b = all.other ? free[Total] : mix[Hidden];
        paired[NoLink].record(all_a, all_b, hit, free[Hidden]);
        paired[Cropped].record(old_a, old_b, hit, free[Crop]);
        const bool amount = y.full_withdrawal || y.withdrawal_amount == y.size;
        const Qty revealed = y.size - y.withdrawal_amount;
        const Range receipt{revealed, revealed};
        paired[Receipt].record(amount ? receipt : old_a, amount ? receipt : old_b, hit,
                               free[Crop]);
        paired[StatusPath].record(mix[StatusTotal], mix[Status], hit, free[Status]);
        paired[OrderOnly].record(mix[Total], mix[Hidden], hit, free[Hidden]);
        paired[Refine].record(free[Hidden], free[OneSecond], hit, free[OneSecond]);
        paired[Priority].record(free[Hidden], mix[Hidden], hit, free[Hidden]);
        paired[SequenceOnly].record(free[Total], free[Hidden], hit, free[Hidden]);
    }
};
struct Ending {
    Coding code;
    Qty n = 0, hit = 0, size = 0, filled = 0, flag = 0, full_flag = 0, own_only = 0, gain = 0,
        gain_at_receipt = 0;
    Qty gap = 0, open_hit = 0;
    Qty status_gap = 0, second_gap = 0, exact_gap = 0, linked_gap = 0, free_forced = 0;
    Qty late_flag = 0;
    void record(const Truth &y, const Envelope &all, const Grid &f, const Grid &m) {
        ++n;
        hit += y.filled > 0;
        size += y.size;
        filled += y.filled;
        flag += y.before_exception;
        full_flag += all.other > 0;
        own_only += y.self_exception && !y.other_exception;
        bool better = !y.before_exception && decision(m[CropTotal]) < 0 &&
                      decision(m[Crop]) == int(y.filled > 0);
        gain += better;
        gain_at_receipt += better && (y.full_withdrawal || y.withdrawal_amount == y.size);
        auto x = safe(f[Hidden], y.size);
        gap += x.high - x.low;
        auto width = [&](Method j) {
            auto z = safe(f[j], y.size);
            return z.high - z.low;
        };
        status_gap += width(Status);
        second_gap += width(OneSecond);
        exact_gap += width(Exact);
        linked_gap += width(Balance);
        free_forced += decision(f[Crop]) == 1;
        late_flag += !y.before_exception && all.other > 0;
        open_hit += y.filled > 0 && decision(f[Hidden]) < 0;
    }
    void write(std::ostream &o) const {
        for (auto v :
             {n, hit, size, filled, flag, full_flag, own_only, gain, gain_at_receipt, gap,
              open_hit, status_gap, second_gap, exact_gap, linked_gap, free_forced, late_flag})
            o << ',' << v;
        code.write(o);
        o << '\n';
    }
};
} // namespace withdraw
