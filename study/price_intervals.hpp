// Secondary sampling audit. Compute the first-fill tests a different way at
// every eligible join. Each visible, positive price spell is scored separately.
#pragma once
#include "price_scoring.hpp"
#include <limits>
#include <unordered_map>
#include <vector>

namespace queue_audit {
struct Alternative {
    Qty n = 0, hit = 0, traded = 0;
    Score ep, op, me, mp;
    void record(bool truth, bool trade, Bound a, Bound b, Bound mixed_a, Bound mixed_b) {
        ++n;
        hit += truth;
        traded += trade;
        ep.record(a, truth);
        op.record(b, truth);
        me.record(mixed_a, truth);
        mp.record(mixed_b, truth);
    }
    static void header(std::ostream &out) {
        out << ",n,hit,traded";
        for (auto m : {E, P, mixedE, mixedP})
            Score::header(out, method_names[m]);
    }
    void write(std::ostream &out) const {
        out << ',' << n << ',' << hit << ',' << traded;
        ep.write(out);
        op.write(out);
        me.write(out);
        mp.write(out);
    }
};
constexpr std::array<const char *, 5> clocks{"first", "shift250", "shift500", "shift750", "all"};
using AlternativeCounts = std::array<std::array<Alternative, 2>, clocks.size()>;

// The lower test can equivalently compare the minimum of depth plus past
// executions with the tag size plus the final number of executions. The
// minimum can be shared across overlapping queries without sampling them.
class Spell {
    using Pair = std::array<Qty, 2>;
    struct Update {
        Qty time, depth, removed, all, ordinary, last;
    };
    struct Join {
        Qty size;
        std::size_t start, stop, fill;
        int mask;
    };
    static constexpr auto never = std::numeric_limits<std::size_t>::max();
    static Pair smaller(Pair a, Pair b) { return {std::min(a[0], b[0]), std::min(a[1], b[1])}; }
    std::vector<Update> chain;
    std::vector<Join> joins;
    std::unordered_map<Qty, std::size_t> by_order;

  public:
    void push(Qty now, Qty serial, Event type, Qty size, Qty volume, int mask) {
        Update x = chain.empty() ? Update{} : chain.back();
        x.time = now;
        x.depth = volume;
        if (type != Event::add) {
            x.removed += size;
            if (type != Event::cancel) {
                x.all += size;
                if (type == Event::ordinary)
                    x.ordinary += size;
                x.last = x.removed;
            }
            auto p = by_order.find(serial);
            if (p != by_order.end()) {
                auto &j = joins[p->second];
                if (type == Event::cancel)
                    j.stop = chain.size();
                else if (j.fill == never)
                    j.fill = chain.size();
                // Once a fill occurs we still need the first withdrawal.
                if (type == Event::cancel)
                    by_order.erase(p);
            }
        }
        if (mask) {
            by_order[serial] = joins.size();
            joins.push_back({size, chain.size(), never, never, mask});
        }
        chain.push_back(x);
    }
    void score(AlternativeCounts &result) const {
        const std::size_t n = chain.size();
        std::vector<Pair> tree(2 * n);
        for (std::size_t p = 0; p < n; ++p)
            tree[n + p] = {chain[p].depth + chain[p].all, chain[p].depth + chain[p].ordinary};
        for (std::size_t p = n - 1; p > 0; --p)
            tree[p] = smaller(tree[2 * p], tree[2 * p + 1]);
        // The time cutoff is monotone; a tagged withdrawal can shorten a
        // particular interval but never changes the next scheduled cutoff.
        std::size_t clock_end = 0;
        for (auto j : joins) {
            const auto a = chain[j.start];
            while (clock_end < n && chain[clock_end].time < a.time + 60 * second)
                ++clock_end;
            const auto end = std::min(clock_end, j.stop);
            const auto z = chain[end - 1];
            const Qty q = a.depth - j.size;
            const bool y = j.fill < end;
            const bool diff = z.all - a.all > z.ordinary - a.ordinary;
            Pair minsum = tree[n + j.start];
            for (auto l = n + j.start, r = n + end; l < r; l /= 2, r /= 2) {
                if (l % 2)
                    minsum = smaller(minsum, tree[l++]);
                if (r % 2)
                    minsum = smaller(minsum, tree[--r]);
            }
            const bool e_possible = z.all > a.all && z.removed - a.removed > q;
            const bool p_possible = z.last - a.removed > q;
            Bound e{z.all - a.all > q || z.depth < j.size, e_possible};
            Bound p{z.all + j.size > minsum[0], p_possible};
            Bound me{z.ordinary - a.ordinary > q || z.depth < j.size, diff || e_possible};
            Bound mp{z.ordinary + j.size > minsum[1], diff || p_possible};
            for (std::size_t k = 0; k < clocks.size(); ++k)
                if (j.mask & (1 << k))
                    result[k][diff].record(y, z.all > a.all, e, p, me, mp);
        }
    }
};

class Sampling {
    std::unordered_map<Qty, Spell> current;
    Qty bucket[2][4]{};

  public:
    AlternativeCounts counts{};
    int label(Qty key, Qty time) {
        auto &bins = bucket[key > 0];
        int mask = 16;
        for (int j = 0; j < 4; ++j) {
            Qty k = (time - j * second / 4) / second;
            if (bins[j] != k) {
                bins[j] = k;
                mask |= 1 << j;
            }
        }
        return mask;
    }
    bool active() const { return !current.empty(); }
    void stop(Qty key) {
        auto z = current.find(key);
        if (z != current.end()) {
            z->second.score(counts);
            current.erase(z);
        }
    }
    void flush() {
        for (auto &z : current)
            z.second.score(counts);
        current.clear();
    }
    void record(Qty key, Qty t, Qty serial, Event kind, Qty qty, Qty level, int mask = 0) {
        auto z = mask ? current.try_emplace(key).first : current.find(key);
        if (z == current.end())
            return;
        z->second.push(t, serial, kind, qty, level, mask);
        if (!level)
            stop(key);
    }
};
} // namespace queue_audit
