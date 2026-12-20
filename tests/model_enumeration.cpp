// Independent share-by-share state oracle. Counts outcomes over all allocations,
// then unions them again by end-of-window information, ignoring message order.
#include "../study/price_model.hpp"
#include <iostream>
#include <map>
#include <set>
#include <tuple>
using namespace queue_audit;
using State = std::array<int, 3>; // earlier shares, remaining tag, subsequent shares
using States = std::set<State>;
using Key = std::array<Qty, 6>;
using Groups = std::map<Key, unsigned>;
static Groups pure_groups, mixed_groups;
static std::uint64_t histories = 0, pure_ok = 0, mixed_ok = 0;

static void require(bool t) {
    if (!t)
        throw std::logic_error("enumerated allocations disagree with formula");
}
static unsigned encode(Bound b) { return b.conflict() ? 0U : (b.open() ? 3U : (b.yes ? 2U : 1U)); }
static States step(const States &old, Event kind, int size, bool relaxed) {
    States out;
    for (State x : old) {
        if (kind == Event::add) {
            x[2] += size;
            out.insert(x);
            continue;
        }
        if (kind == Event::ordinary || (kind == Event::different && !relaxed)) {
            int left = size;
            for (auto &slot : x) {
                const int take = std::min(slot, left);
                slot -= take;
                left -= take;
            }
            if (!left)
                out.insert(x);
            continue;
        }
        for (int a = 0; a <= std::min(x[0], size); ++a) {
            int max_tag = kind == Event::cancel ? 0 : std::min(size - a, x[1]);
            for (int t = 0; t <= max_tag; ++t) {
                const int b = size - a - t;
                if (b <= x[2])
                    out.insert({x[0] - a, x[1] - t, x[2] - b});
            }
        }
    }
    return out;
}
static unsigned labels(const States &set, Qty s) {
    unsigned mask = 0;
    for (auto st : set)
        mask |= (st[1] < s ? 2U : 1U);
    return mask;
}
// For the individual-record sensitivity, an execution must be wholly
// allocated to one of three blocks. This admits at least every allocation
// from a book of individual orders. We test containment, not equality.
static std::uint64_t records = 0, arbitrary_records = 0;
static States one_block(const States &old, Event kind, int n, bool impose) {
    if (kind == Event::cancel || kind == Event::add)
        return step(old, kind, n, true);
    States next;
    for (const State &levels : old)
        for (int k = 0; k < 3; ++k) {
            if (levels[k] == 0)
                continue;
            if (levels[k] >= n) {
                auto x = levels;
                x[k] -= n;
                next.insert(x);
            }
            if (impose && kind == Event::ordinary)
                break;
        }
    return next;
}
static void walk(Flow f, const States &p, const States &m, const States &u,
                 const States &no_rank, int length) {
    ++histories;
    const auto pred = f.classify();
    unsigned x = labels(p, f.s), y = labels(m, f.s);
    require(f.pure.valid == bool(x) && f.mixed.valid == bool(y));
    if (x) {
        ++pure_ok;
        require(x == encode(pred[P]));
        // Whole-window information includes no partition of trades here.
        pure_groups[{f.q, f.s, f.trades, f.removed, f.depth, 0}] |= x;
        for (std::size_t i = 0; i < widths_ms.size(); ++i)
            require((encode(f.bucket(i)) & x) == x);
    }
    if (y) {
        ++mixed_ok;
        require(y == encode(pred[mixedP]));
        mixed_groups[{f.q, f.s, f.ordinary, f.trades, f.removed, f.depth}] |= y;
        require((encode(pred[flagP]) & y) == y);
    }
    unsigned ranked = labels(u, f.s), unrestricted = labels(no_rank, f.s);
    auto single = f.indivisible(pred);
    if (ranked) {
        ++records;
        require((unrestricted & ranked) == ranked && (y & ranked) == ranked);
        for (auto rule : single)
            require((encode(rule) & ranked) == ranked);
    }
    if (unrestricted) {
        ++arbitrary_records;
        for (int k = 0; k < 2; ++k)
            require((encode(single[k]) & unrestricted) == unrestricted);
    }
    if (length == 5 || f.depth == 0)
        return;
    for (Event k : {Event::add, Event::cancel, Event::ordinary, Event::different})
        for (int n = 1; n <= 3; ++n) {
            if (k != Event::add && n > f.depth)
                continue;
            Flow next = f;
            next.step(k, n, Qty(length) * 3'500'000);
            walk(next, step(p, k, n, false), step(m, k, n, true), one_block(u, k, n, true),
                 one_block(no_rank, k, n, false), length + 1);
        }
}
// Try arbitrary priority assignments, including FIFO violations. A one-share
// service can be taken from any of the three blocks in this experiment.
static std::uint64_t labelled = 0, mistaken_positive = 0, mistaken_negative = 0;
static void challenge(Flow f, State shares, int depth, bool passed_tag, bool jumped) {
    ++labelled;
    auto d = f.classify();
    const bool hit = shares[1] < f.s;
    for (auto m : {mixedE, mixedP}) {
        if (!hit && d[m].yes) {
            ++mistaken_positive;
            require(passed_tag);
        }
        if (hit && !d[m].possible) {
            ++mistaken_negative;
            require(jumped);
        }
    }
    if (depth == 6 || !f.depth)
        return;
    auto added = f;
    added.step(Event::add, 1, depth);
    auto more = shares;
    ++more[2];
    challenge(added, more, depth + 1, passed_tag, jumped);
    for (int k = 0; k < 3; ++k) {
        if (!shares[k])
            continue;
        auto fewer = shares;
        --fewer[k];
        for (auto type : {Event::cancel, Event::ordinary, Event::different}) {
            if (k == 1 && type == Event::cancel)
                continue;
            auto next = f;
            next.step(type, 1, depth);
            const bool ordinary = type == Event::ordinary;
            const bool skips = ordinary && !hit && k == 2;
            const bool skips_earlier = ordinary && !hit && k == 1 && shares[0] > 0;
            challenge(next, fewer, depth + 1, passed_tag || skips, jumped || skips_earlier);
        }
    }
}

int main() {
    for (int q = 1; q <= 4; ++q)
        for (int s = 1; s <= 3; ++s) {
            States initial{{q, s, 0}};
            walk(Flow(q, s), initial, initial, initial, initial, 0);
            challenge(Flow(q, s), {q, s, 0}, 0, false, false);
        }
    for (auto &kv : pure_groups) {
        auto [q, s, a, r, d, unused] = kv.first;
        (void)unused;
        require(kv.second == encode({a > q || d < s, a > 0 && r > q}));
    }
    for (auto &kv : mixed_groups) {
        auto [q, s, o, a, r, d] = kv.first;
        require(kv.second == encode({(o > q || d < s), (a > o || (o > 0 && r > q))}));
    }
    require(mistaken_positive > 0 && mistaken_negative > 0);
    require(records > 0 && arbitrary_records > records);
    std::cout << records << " single-block mixed, " << arbitrary_records
              << " single-block unrestricted\n";
    std::cout << labelled << " labelled paths including arbitrary priority\n";
    std::cout << histories << " nonnegative paths, " << pure_ok << " pure and " << mixed_ok
              << " mixed feasible, " << pure_groups.size() << " pure and " << mixed_groups.size()
              << " mixed endpoint sets\n";
}
