// Quantity identification at a single price. No order identities or future marks.
// Quantities and decrements are integer shares. An aggregate can be split.
#pragma once
#include <algorithm>
#include <array>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string_view>
namespace withdraw {
using Qty = std::int64_t;
constexpr Qty second = 1'000'000'000;

constexpr Qty inf = std::numeric_limits<Qty>::max() / 4;
inline void require(bool x, const char *why) {
    if (!x)
        throw std::runtime_error(why);
}
enum class Action { Add, Cancel, Retire, Ordinary, Other };
inline bool reduction(Action e) { return e == Action::Cancel || e == Action::Retire; }
inline bool trade(Action e) { return e == Action::Ordinary || e == Action::Other; }
enum class Service { Unrestricted, Mixed, Fifo };
struct Range {
    Qty low = inf, high = -1;
    bool valid() const { return low <= high; }
    void include(Range x) {
        if (!x.valid())
            return;
        low = std::min(low, x.low);
        high = std::max(high, x.high);
    }
    Range intersect(Qty minimum, Qty maximum) const {
        return {std::max(low, minimum), std::min(high, maximum)};
    }
    Range with_first_size(Qty size) const {
        if (!valid())
            return {};
        if (low > 0)
            return intersect(size, high);
        return high >= size ? *this : Range{0, 0};
    }
    bool operator==(const Range &r) const {
        return (!valid() && !r.valid()) || (low == r.low && high == r.high);
    }
};
enum class Report { Unlinked, Stayed, Withdrew };
// A protected prefix ends immediately before any possible first withdrawal.
// The frontier tracks min and max (earlier + residual), and min residual.
struct Frontier {
    Qty Q, S, B, smallest, largest, residual;
    Qty ordinary = 0, flexible = 0, cancel = 0, minimum_trade = inf;
    Service service;
    bool feasible = true;
    Frontier(Qty q, Qty s, Service v)
        : Q(q), S(s), B(q + s), smallest(B), largest(B), residual(s), service(v) {
        require(q >= 0 && s > 0, "bad initial quantity");
    }
    Qty executions() const { return ordinary + flexible; }
    Qty removals() const { return executions() + cancel; }
    void step(Action e, Qty d) {
        require(d > 0 && (e == Action::Add || B >= d), "nonpositive or excessive flow");
        if (e == Action::Add) {
            B += d;
            return;
        }
        B -= d;
        if (reduction(e)) {
            cancel += d;
            smallest = std::max(residual, smallest - d);
            largest = std::min(largest, B);
        } else {
            const bool free = service == Service::Unrestricted ||
                              (service == Service::Mixed && e == Action::Other);
            // Necessary, not sufficient, in the single-message sensitivity.
            if (free || removals() >= Q)
                minimum_trade = std::min(minimum_trade, d);
            smallest = std::max<Qty>(0, smallest - d);
            if (free) {
                flexible += d;
                residual = std::max<Qty>(0, residual - d);
                largest = std::min(largest, B);
            } else {
                ordinary += d;
                residual = std::min(residual, smallest);
                largest = std::max<Qty>(0, largest - d);
            }
        }
        feasible &= smallest <= largest;
    }
    Range prefix() const {
        if (!feasible)
            return {};
        return {std::max<Qty>(0, S - largest), S - residual};
    }
    Range candidate() const { return prefix().intersect(0, S - 1); }
    // Full removal discloses the old balance. Partial size only bounds it.
    Range balance(Action e, Qty d) const {
        require(reduction(e) && d > 0 && d <= B, "withdrawal record");
        return prefix().intersect(e == Action::Retire ? S - d : 0, S - d);
    }
    Range totals(Report report) const {
        bool must = report == Report::Withdrew, protect = report == Report::Stayed;
        if ((must && !cancel) || (protect && B + executions() < S))
            return {};
        Qty lo = (!cancel || protect) ? std::min(S, std::max<Qty>({0, ordinary - Q, S - B})) : 0;
        Qty ahead = std::max<Qty>(0, Q - cancel + int(must));
        Qty hi = std::min(S - int(must), flexible + std::max<Qty>(0, ordinary - ahead));
        return {lo, hi};
    }
};
enum Method {
    Total,
    Hidden,
    StatusTotal,
    Status,
    FiveSeconds,
    OneSecond,
    HundredMs,
    TenMs,
    OneMs,
    Exact,
    Balance,
    SizedHidden,
    SizedStatus,
    SizedSecond,
    SizedExact,
    CropTotal,
    Crop,
    WallSecond,
    MethodCount
};
constexpr std::array<const char *, MethodCount> method{
    "total",        "hidden",      "status_total", "status",     "five_s",  "one_s",
    "ms100",        "ms10",        "ms1",          "exact",      "balance", "sized_hidden",
    "sized_status", "sized_one_s", "sized_exact",  "crop_total", "crop",    "wall_s"};
constexpr std::array<Qty, 5> bins{5 * second, second, second / 10, second / 100, second / 1000};
using Grid = std::array<Range, MethodCount>;
// A record is indexed in the sequence of anonymous changes after insertion.
// The coarsest observers do not consult the record or its timestamp.
struct Signal {
    Qty index = -1, elapsed = 0, offset = 0;
    bool observed() const { return index >= 0; }
};
struct Sequence {
    Frontier state;
    Grid ranges{};
    bool seen = false;
    Sequence(Qty q, Qty s, Service m) : state(q, s, m) {}
    void consider(Qty j, Qty time, Action event, Qty size, Signal report) {
        if (!reduction(event))
            return;
        auto r = state.candidate();
        auto ledger = state.balance(event, size);
        auto sized = ledger.with_first_size(state.minimum_trade);
        ranges[Hidden].include(r);
        ranges[SizedHidden].include(sized);
        if (!report.observed())
            return;
        ranges[Status].include(r);
        ranges[SizedStatus].include(sized);
        for (std::size_t k = 0; k < bins.size(); ++k) {
            if (time / bins[k] == report.elapsed / bins[k]) {
                ranges[FiveSeconds + k].include(r);
                if (k == 1)
                    ranges[SizedSecond].include(sized);
            }
        }
        if ((time + report.offset) / second == (report.elapsed + report.offset) / second)
            ranges[WallSecond].include(r);
        if (j == report.index) {
            require(!seen && time == report.elapsed, "bad event index");
            seen = true;
            ranges[Exact] = r;
            ranges[Balance] = ledger;
            ranges[SizedExact] = sized;
            ranges[Crop] = state.prefix();
            ranges[CropTotal] = state.totals(Report::Stayed);
        }
    }
    void step(Qty j, Qty time, Action event, Qty size, Signal report) {
        consider(j, time, event, size, report);
        state.step(event, size);
    }
    Grid finish(Signal report) const {
        auto a = ranges;
        require(seen == report.observed(), "receipt outside observation");
        const Range keep = state.prefix();
        const auto atom = keep.with_first_size(state.minimum_trade);
        a[Total] = state.totals(Report::Unlinked);
        a[Hidden].include(keep);
        a[SizedHidden].include(atom);
        a[StatusTotal] = state.totals(seen ? Report::Withdrew : Report::Stayed);
        if (!seen) {
            for (int i = Status; i <= Balance; i++)
                a[i] = keep;
            a[SizedStatus] = a[SizedSecond] = a[SizedExact] = atom;
            a[WallSecond] = keep;
            a[Crop] = keep;
            a[CropTotal] = a[StatusTotal];
        }
        return a;
    }
};
} // namespace withdraw
