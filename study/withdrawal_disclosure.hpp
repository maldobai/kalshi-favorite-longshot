// Design one extra bit conditional on having a first withdrawal.
// The policy is computed entirely from public candidate extrema.
// The actual event selects the reply only after all cutoffs are fixed.
#pragma once
#include "withdrawal.hpp"
#include <ostream>
#include <vector>
namespace withdraw {
constexpr std::array<const char *, 3> splits{"half", "median", "split"};
using Replies = std::array<Range, splits.size()>;
struct Options {
    struct Position {
        Qty index, time;
        Range f;
    };
    std::vector<Position> rows;
    void add(Qty j, Qty t, Range f) {
        if (!f.valid())
            return;
        if (!rows.empty()) {
            const auto &last = rows.back();
            require(last.index < j && last.time <= t && last.f.low <= f.low &&
                        last.f.high <= f.high,
                    "unordered candidate endpoints");
        }
        rows.push_back({j, t, f});
    }
    Qty size() const { return Qty(rows.size()); }
    // Diameter for candidates in [a,b) in the maximum coordinate norm.
    Qty diameter(Qty a, Qty b) const {
        if (a == b)
            return 0;
        auto l = rows[a].f, r = rows[b - 1].f;
        return std::max(r.low - l.low, r.high - l.high);
    }
    Qty error(Qty cut) const { return std::max(diameter(0, cut), diameter(cut, size())); }
    struct Rule {
        std::array<Qty, splits.size()> cut;
        Qty profiles = 1;
    };
    Rule design() const {
        require(!rows.empty(), "no first withdrawal possible");
        Rule r{{0, (size() + 1) / 2, 1}, 1};
        Qty best = inf;
        for (Qty i = 0; i < size(); ++i) {
            r.cut[0] += rows[i].time < 30 * second;
            if (!i)
                continue;
            r.profiles += !(rows[i - 1].f == rows[i].f);
            auto loss = error(i);
            if (loss < best) {
                r.cut[2] = i;
                best = loss;
            }
        }
        return r;
    }
    Range reply(Qty cut, Qty record) const {
        const bool early = cut == size() || record < rows[cut].index;
        const auto a = early ? 0 : cut;
        const auto b = early ? cut : size();
        require(a < b, "empty reply");
        return {rows[a].f.low, rows[b - 1].f.high};
    }
};
struct Coding {
    Qty none = 0, one = 0, two = 0, more = 0, narrowed = 0;
    Qty records = 0, profiles = 0, half = 0, median = 0, split = 0, baseline = 0;
    Qty early = 0, late = 0, sec_early = 0, sec_late = 0;
    Replies record(const Options &v, Signal signal, const Grid &f) {
        if (!signal.observed())
            return {f[Status], f[Status], f[Status]};
        const auto rule = v.design();
        Qty k = rule.profiles;
        records += v.size();
        profiles += k;
        none += k == 1;
        one += k == 2;
        two += k == 3 || k == 4;
        more += k > 4;
        baseline += v.diameter(0, v.size());
        half += v.error(rule.cut[0]);
        median += v.error(rule.cut[1]);
        split += v.error(rule.cut[2]);
        Replies out;
        for (std::size_t i = 0; i < out.size(); ++i)
            out[i] = v.reply(rule.cut[i], signal.index);
        const auto full = f[Status], sec = f[OneSecond], exact = f[Exact];
        narrowed += out[2] == exact;
        early += exact.low - full.low;
        late += full.high - exact.high;
        sec_early += exact.low - sec.low;
        sec_late += sec.high - exact.high;
        return out;
    }
    static void header(std::ostream &o) {
        o << ",bits_zero,bits_one,bits_two,bits_more,split_exact,candidate_records,profiles,"
             "half_error,median_error,split_error,status_error,early_gap,late_gap,second_early,"
             "second_late";
    }
    void write(std::ostream &o) const {
        for (auto x : {none, one, two, more, narrowed, records, profiles, half, median, split,
                       baseline, early, late, sec_early, sec_late})
            o << ',' << x;
    }
};
} // namespace withdraw
