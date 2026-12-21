// Allocation oracle for the withdrawal paper. Derive identified sets from
// all feasible assignments to earlier, tagged and later units, independently
// of the frontier recursion. A first withdrawal freezes the outcome.
#include "../study/withdrawal_individual.hpp"
#include "../study/withdrawal_disclosure.hpp"
#include <set>
#include <map>
#include <iostream>
#include <tuple>
#include <vector>
using namespace withdraw;
using namespace std;
using Block = array<int, 3>;
using States = set<Block>;
using Key = array<int, 6>;
using Labels = set<int>;
struct Message {
    Action type;
    int size;
    Qty t;
};
constexpr Action add = Action::Add, cancel = Action::Cancel, retire = Action::Retire;
constexpr Action ord = Action::Ordinary, away = Action::Other;
static Range extrema(const Labels &items) {
    if (items.empty())
        return {};
    return {*items.begin(), *items.rbegin()};
}
static void merge(Labels &x, const Labels &y) { x.insert(y.begin(), y.end()); }
static void compare(Range x, const Labels &y, const char *why) {
    if (!(x == extrema(y))) {
        cerr << why << " estimated " << x.low << "," << x.high << " actual " << extrema(y).low
             << "," << extrema(y).high << '\n';
        throw logic_error(why);
    }
}
struct Records {
    States live;
    array<Labels, 7> choices, amount;
};
struct Census {
    long long paths = 0, cases = 0, terminals = 0, check_single = 0;
    map<Key, array<Labels, 3>> endsets;
    vector<Message> path;
    Service model;
    explicit Census(Service c) : model(c) {}
    bool ordered(Action k) { return k == ord && model == Service::Mixed; }
    Records next(const Records &last, Message e, int s, bool single) {
        Records r;
        r.choices = last.choices;
        r.amount = last.amount;
        int n = e.size, k = int(path.size());
        for (auto b : last.live) {
            if (e.type == add) {
                b[2] += n;
                r.live.insert(b);
                continue;
            }
            for (int x = 0; x <= min(n, b[0]); x++)
                for (int y = 0; y <= min(n - x, b[1]); y++) {
                    int z = n - x - y;
                    if (z > b[2])
                        continue;
                    if (single && (x > 0) + (y > 0) + (z > 0) > 1)
                        continue;
                    if (ordered(e.type) && ((y && x != b[0]) || (z && (x != b[0] || y != b[1]))))
                        continue;
                    if (reduction(e.type) && y) {
                        r.choices[k].insert(s - b[1]);
                        if (y == n && (e.type == cancel || b[1] == y))
                            r.amount[k].insert(s - b[1]);
                    } else
                        r.live.insert({b[0] - x, b[1] - y, b[2] - z});
                }
        }
        return r;
    }
    static Labels final(const Records &r, int s) {
        Labels a;
        for (auto b : r.live)
            a.insert(s - b[1]);
        return a;
    }
    void walk(int q, int s, int depth, int limit, const Records &r, const Records &one,
              Frontier f, bool groups) {
        ++paths;
        auto kept = final(r, s);
        compare(f.prefix(), kept, "protected");
        if (!kept.empty()) {
            require(int(kept.size()) == *kept.rbegin() - *kept.begin() + 1, "gap in residual");
            for (Qty t = f.residual; t <= min(s, int(f.smallest)); ++t)
                require(r.live.count({int(f.smallest - t), int(t), int(f.B - f.smallest)}),
                        "first segment");
            for (Qty h = f.smallest; h <= f.largest; ++h) {
                int t = min(Qty(s), h);
                require(r.live.count({int(h - t), t, int(f.B - h)}), "second segment");
            }
        }
        Labels all = kept, left, atom = final(one, s);
        for (int k = 0; k < depth; k++) {
            merge(left, r.choices[k]);
            merge(atom, one.amount[k]);
        }
        // For a reported first withdrawal, under unrestricted service
        // its exact-event first-fill conclusion is a three-state statistic.
        if (model == Service::Unrestricted) {
            int available = q + s, lowest = available, traded = 0, prior_class = -1;
            for (int k = 0; k < depth; ++k) {
                const auto &c = r.choices[k];
                if (!c.empty()) {
                    int from_steps = (s == 1 || !traded) ? 0 : lowest < s ? 2 : 1;
                    int from_labels = *c.rbegin() == 0 ? 0 : *c.begin() > 0 ? 2 : 1;
                    require(from_steps == from_labels && prior_class <= from_steps,
                            "first-fill timing");
                    prior_class = from_steps;
                }
                auto event = path[k];
                if (trade(event.type))
                    traded += event.size;
                available += event.type == add ? event.size : -event.size;
                lowest = min(lowest, available);
            }
        }
        merge(all, left);
        require(!all.empty(), "nonnegative path has no allocation");
        if (groups) {
            Key key{q,
                    s,
                    int(f.B - q - s + f.removals()),
                    int(f.ordinary),
                    int(f.flexible),
                    int(f.cancel)};
            auto &x = endsets[key];
            merge(x[0], all);
            merge(x[1], kept);
            merge(x[2], left);
        }
        for (int k = -1; k < depth; k++) {
            if (k >= 0 && !reduction(path[k].type))
                continue;
            ++cases;
            Signal signal{k, k < 0 ? 0 : path[k].t, second - 500'000};
            Sequence seq(q, s, model);
            for (int i = 0; i < depth; i++)
                seq.step(i, path[i].t, path[i].type, path[i].size, signal);
            auto v = seq.finish(signal);
            compare(v[Hidden], all, "unlinked");
            compare(v[Status], k < 0 ? kept : left, "status");
            compare(v[Exact], k < 0 ? kept : r.choices[k], "index");
            compare(v[Balance], k < 0 ? kept : r.amount[k], "balance");
            auto contains = [&](Range x, const Labels &y) {
                if (y.empty())
                    return;
                require(x.valid() && x.low <= *y.begin() && x.high >= *y.rbegin(),
                        "whole-order filter");
                ++check_single;
            };
            contains(v[SizedHidden], atom);
            contains(v[SizedExact], k < 0 ? final(one, s) : one.amount[k]);
            Labels wall;
            if (k < 0)
                wall = kept;
            else
                for (int j = 0; j < depth; j++) {
                    if ((path[k].t + signal.offset) / second ==
                        (path[j].t + signal.offset) / second)
                        merge(wall, r.choices[j]);
                }
            compare(v[WallSecond], wall, "absolute second");
            Labels atom_status, atom_second;
            for (size_t a = 0; a < bins.size(); ++a) {
                Labels local;
                if (k < 0)
                    local = kept;
                else
                    for (int j = 0; j < depth; ++j)
                        if (path[k].t / bins[a] == path[j].t / bins[a])
                            merge(local, r.choices[j]);
                compare(v[FiveSeconds + a], local, "time bin");
            }
            if (k < 0) {
                atom_status = atom_second = final(one, s);
            } else
                for (int j = 0; j < depth; ++j) {
                    merge(atom_status, one.amount[j]);
                    if (path[j].t / second == path[k].t / second)
                        merge(atom_second, one.amount[j]);
                }
            contains(v[SizedStatus], atom_status);
            contains(v[SizedSecond], atom_second);
        }
        if (depth == limit || !f.B)
            return;
        for (Action a : {add, cancel, retire, ord, away})
            for (int n = 1; n <= (groups ? 1 : 3); n++) {
                if (groups && a == retire)
                    continue; // no type in the totals
                if (a != add && n > f.B)
                    continue;
                if (model == Service::Unrestricted && a == ord)
                    continue;
                const Qty times[]{0, 0, 1000000, 1000000000, 1002000000, 5000000000, 59000000000};
                Message e{a, n, times[depth]};
                auto after = next(r, e, s, false), atomic = next(one, e, s, true);
                auto z = f;
                z.step(a, n);
                path.push_back(e);
                walk(q, s, depth + 1, limit, after, atomic, z, groups);
                path.pop_back();
            }
    }
    void test() {
        for (int q = 1; q <= 3; ++q)
            for (int s = 1; s <= 4; ++s) {
                Records initial;
                initial.live.insert({q, s, 0});
                for (bool g : {true, false})
                    walk(q, s, 0, g ? 7 : 4, initial, initial, Frontier(q, s, model), g);
            }
        for (auto &x : endsets) {
            auto [q, s, i, o, a, c] = x.first;
            Frontier f(q, s, model);
            f.B = q + s + i - o - a - c;
            f.ordinary = o;
            f.flexible = a;
            f.cancel = c;
            int j = 0;
            for (Report r : {Report::Unlinked, Report::Stayed, Report::Withdrew}) {
                compare(f.totals(r), x.second[j++], "totals");
                ++terminals;
            }
        }
        cout << (model == Service::Mixed ? "mixed" : "free") << ' ' << paths << " path visits, "
             << cases << " reports, " << terminals << " totals, " << check_single
             << " native containment checks\n";
    }
};
// Independent exhaustive exercise for the one-recipient size restriction.
// Carry all live (balance, first withdrawal, frozen fill) tuples forward,
// including balances after partial withdrawals. No reverse pass or shifts.
struct Single {
    using State = array<int, 3>;
    using Choices = set<State>;
    vector<Change> path;
    long long reports = 0;
    bool strict = false;
    Choices next(const Choices &states, int depth, int j, Change e) {
        Choices out;
        const int d = int(e.size);
        for (auto a : states) {
            auto [r, k, x] = a;
            if (e.event == add) {
                out.insert(a);
                continue;
            }
            if (depth - r >= d)
                out.insert(a);
            if (r < d || (e.event == retire && r != d) || (strict && e.event == cancel && r == d))
                continue;
            if (k == -1) {
                if (trade(e.event))
                    x += d;
                else
                    k = j;
            }
            out.insert({r - d, k, x});
        }
        return out;
    }
    void walk(int q, int s, int depth, const Choices &states, int scale, int limit) {
        int n = int(path.size());
        for (int i = -1; i < n; ++i) {
            if (i >= 0 && !reduction(path[i].event))
                continue;
            ++reports;
            Signal obs{i, i < 0 ? 0 : path[i].time};
            auto a = individual(
                q, s, n, [&](int j) { return path[j]; }, obs, strict);
            array<Labels, 6> y;
            for (auto [r, k, x] : states) {
                (void)r;
                y[0].insert(x);
                if ((i >= 0) != (k >= 0))
                    continue;
                y[1].insert(x);
                if (i == k)
                    y[5].insert(x);
                int t = 2;
                for (Qty h : {second, second / 10, second / 1000}) {
                    if (i < 0 || path[i].time / h == path[k].time / h)
                        y[t].insert(x);
                    ++t;
                }
            }
            for (int j = 0; j < 6; ++j)
                compare(a[j], y[j], "one recipient");
        }
        if (n >= limit || !depth)
            return;
        for (Action k : {add, ord, cancel, retire})
            for (int d = 1; d <= 3; ++d) {
                int amt = d * scale;
                if (k != add && amt > depth)
                    continue;
                Qty clocks[] = {0, 1000000, 100000000, second};
                Change event{k, amt, clocks[n]};
                path.push_back(event);
                walk(q, s, depth + (k == add ? amt : -amt), next(states, depth, n, event), scale,
                     limit);
                path.pop_back();
            }
    }
    void test() {
        for (bool b : {false, true}) {
            strict = b;
            for (int scale : {1, 63, 64, 65, 100})
                for (int q = 1; q <= 2; ++q)
                    for (int s = 1; s <= 3; ++s) {
                        int size = scale * s;
                        walk(q * scale, size, (q + s) * scale, {{size, -1, 0}}, scale,
                             scale == 1 ? 4 : 3);
                    }
        }
        cout << "one recipient " << reports << " reports\n";
    }
};

// Check the two-reply minimum against ALL partitions, including noncontiguous ones.
struct TwoReplies {
    long long paths = 0, partitions = 0;
    Options v;
    void enumerate(Qty left = 0, Qty right = 0) {
        const Qty n = v.size();
        if (n) {
            ++paths;
            const auto rule = v.design();
            Qty best = inf;
            for (int bits = 0; bits < (1 << n); ++bits) {
                ++partitions;
                Range l[2], u[2];
                for (int j = 0; j < n; ++j) {
                    int g = (bits >> j) & 1;
                    auto f = v.rows[j].f;
                    l[g].include({f.low, f.low});
                    u[g].include({f.high, f.high});
                }
                Qty distance = 0;
                for (auto t : {l[0], u[0], l[1], u[1]})
                    if (t.valid())
                        distance = max(distance, t.high - t.low);
                best = min(best, distance);
            }
            require(best == v.error(rule.cut[2]), "better binary report exists");
            for (auto c : rule.cut)
                for (Qty j = 0; j < n; ++j) {
                    Range expected;
                    for (Qty k = 0; k < n; ++k)
                        if ((k < c) == (j < c))
                            expected.include(v.rows[k].f);
                    require(v.reply(c, v.rows[j].index) == expected, "incorrect mapping");
                }
        }
        if (n == 5)
            return;
        for (Qty x = left; x <= 4; ++x)
            for (Qty y = max(x, right); y <= 4; ++y) {
                v.add(n * 3 + 2, n * 12 * second, {x, y});
                enumerate(x, y);
                v.rows.pop_back();
            }
    }
    void test() {
        enumerate();
        cout << "binary disclosure " << paths << " lists, " << partitions << " partitions\n";
    }
};

int main() {
    TwoReplies().test();
    Single().test();
    Census(Service::Mixed).test();
    Census(Service::Unrestricted).test();
}
