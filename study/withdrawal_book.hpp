// Streaming reconstruction common to TotalView-ITCH and TAQ Integrated.
#pragma once
#include "withdrawal_budget.hpp"
#include "withdrawal_individual.hpp"
#include <cstdlib>
#include <deque>
#include <fstream>
#include <map>
#include <memory>
#include <set>
#include <unordered_map>
#include <utility>

namespace withdraw {
using Id = std::uint64_t;
using std::map;
using std::set;
constexpr Qty begin_clock = 34'500 * second;
constexpr Qty market_open = 34'200 * second;
struct Order {
    Qty price, remaining, serial, birth;
    int side;
    bool served = false;
};
struct History {
    std::vector<Update> updates;
    Stop cause = Full;
};
struct Candidates {
    Id age = 0, rank = 0, prior = 0, price = 0, skip = 0, last = 0;
    bool served = false;
};
struct Level {
    Qty volume = 0;
    map<Qty, Id> age;
    set<Id> live, part, other, miss;
    map<Qty, Id> time_order;
    map<Id, Qty> last_service;
    std::shared_ptr<History> path;
    Candidates candidates(bool numeric) const {
        if (age.size() < 2)
            return {};
        Id a = age.begin()->second;
        if (!numeric)
            return {a};
        Id x = *live.begin();
        return {a,
                x,
                part.empty() ? x : *part.begin(),
                other.empty() ? x : *other.begin(),
                miss.empty() ? x : *miss.begin(),
                time_order.empty() ? x : time_order.rbegin()->second};
    }
    void enter(Id id, Qty seq, bool numeric) {
        require(age.emplace(seq, id).second, "duplicate rank");
        if (numeric)
            require(live.insert(id).second, "duplicate reference");
    }
    void service(Id id, Qty seq, bool exceptional) {
        part.insert(id);
        if (exceptional)
            other.insert(id);
        if (id != *live.begin())
            miss.insert(id);
        if (last_service.count(id))
            time_order.erase(last_service.at(id));
        last_service[id] = seq;
        time_order[seq] = id;
    }
    void remove(Id id, Qty seq, bool numeric) {
        require(age.erase(seq) == 1, "absent rank");
        if (!numeric)
            return;
        live.erase(id);
        part.erase(id);
        other.erase(id);
        miss.erase(id);
        if (last_service.count(id)) {
            time_order.erase(last_service[id]);
            last_service.erase(id);
        }
    }
    void send(const Update &e) {
        if (path) {
            if (path.use_count() == 1)
                path.reset(); // no pending tag needs this history
            else
                path->updates.push_back(e);
        }
    }
    void stop(Stop reason) {
        if (path) {
            path->cause = reason;
            path.reset();
        }
    }
};
struct Tag {
    Qty born, price, size, older, serial, epoch;
    int side, mask;
    Source source;
    std::size_t index;
    std::shared_ptr<History> path;
};
struct Direct {
    Qty n = 0, qty = 0, age = 0, strict = 0, rank = 0, both = 0, split = 0, post = 0, first = 0,
        first_pass = 0, first_rank = 0;
    Qty eligible = 0, time_age = 0, time_rank = 0, prior = 0, price = 0, skip = 0, last = 0,
        disagree = 0;
    Qty born_open = 0, open_pass = 0, pre_pass = 0, first_service = 0, first_service_pass = 0,
        better = 0, away_print = 0;
    void write(std::ostream &f) const {
        for (auto x :
             {n,        qty,       age,       strict,     rank,          both,
              split,    post,      first,     first_pass, first_rank,    eligible,
              time_age, time_rank, prior,     price,      skip,          last,
              disagree, born_open, open_pass, pre_pass,   first_service, first_service_pass,
              better,   away_print})
            f << ',' << x;
        f << '\n';
    }
};
constexpr std::array<const char *, 7> valuations{"hidden",      "status", "one_s",       "split",
                                                 "first_trade", "exact",  "whole_second"};
struct Output {
    std::ofstream stocks, est, paired, ends, direct, requests, marks;
    explicit Output(const string &dir)
        : stocks(dir + "/stocks.csv"), est(dir + "/estimates.csv"),
          paired(dir + "/pairs_out.csv"), ends(dir + "/endings.csv"), direct(dir + "/direct.csv"),
          requests(dir + "/requests.csv"), marks(dir + "/benchmarks.csv") {
        marks << "symbol,quote,info,same_mid,";
        Count::header(marks);
        Budget::header(requests);
        require(stocks && est && paired && ends && direct && requests && marks,
                "cannot open outputs");
        stocks << "symbol,listing,state,adds,replaces,modifies,executions,cancels,retirements,"
                  "backsteps,sequence_gaps,interruptions,live_end,eligible,tags,legacy_tags,add_"
                  "tags,spaced_tags,"
                  "old_same,old_nonrise,old_temporary,marked,nonpositive_size\n";
        est << "symbol,sample,service,info,";
        Count::header(est);
        paired << "symbol,sample,contrast,n,hits,start_open,end_open,start_wrong,end_wrong,"
                  "new_yes,new_no,new_wrong,reopen,flips,also_free\n";
        ends << "symbol,ending,n,hits,shares,filled,flag,full_flag,only_self,crop_gain,"
                "gain_known_quantity,blind_width,blind_open_hits,status_width,one_s_width,"
                "exact_width,balance_width,free_crop_yes,late_flag";
        Coding::header(ends);
        ends << "\n";
        direct << "symbol,period,different,contested,n,quantity,age,strict,rank,neither,disagree,"
                  "post,"
                  "first,first_pass,first_rank,frozen,frozen_age,frozen_rank,prior,prior_price,"
                  "prior_skip,"
                  "prior_last,price_skip_diff,opening,open_pass,pre_pass,first_service,first_"
                  "service_pass,"
                  "better,printed_other\n";
    }
    void close() {
        for (auto p : {&stocks, &est, &paired, &ends, &direct, &requests, &marks}) {
            p->close();
            require(p->good(), "failed to write");
        }
    }
};
struct Pending {
    int side;
    Qty price, birth;
    Direct *counter;
};
// Exploratory alternatives to the frozen rule. None uses execution identity,
// the realized quantity or a future valuation price in the choice of cut.
constexpr std::array<const char *, 4> alternatives{"first_trade", "stamp_cut", "second_cut",
                                                   "adjacent"};
inline std::array<Range, alternatives.size()> alignment(const Options &v, Qty first_trade,
                                                        Signal signal, const Grid &f) {
    if (!signal.observed())
        return {f[Status], f[Status], f[Status], f[Status]};
    auto cut = [&](Qty unit) {
        Qty selected = v.size(), loss = inf;
        for (Qty j = 1; j < v.size(); ++j) {
            if (v.rows[j - 1].time / unit == v.rows[j].time / unit)
                continue;
            auto z = v.error(j);
            if (z < loss) {
                loss = z;
                selected = j;
            }
        }
        return selected;
    };
    Qty before = 0;
    for (const auto &r : v.rows)
        before += r.index < first_trade;
    const auto time = cut(1), sec = cut(second);
    Range wide;
    for (const auto &r : v.rows) {
        const auto delta = r.time / second - signal.elapsed / second;
        if (-1 <= delta && delta <= 1)
            wide.include(r.f);
    }
    return {v.reply(before, signal.index), v.reply(time, signal.index),
            v.reply(sec, signal.index), wide};
}

struct Book {
    string name;
    char listing = '-';
    bool listed = false, numeric = true, live = false, operational = true, complete = false;
    Qty horizon = 60 * second;
    Qty stop = 0, clock = 0, serial = 0, trades = 0, epoch = 0, opening = 0;
    Qty adds = 0, replacements = 0, modifies = 0, executions = 0, cancels = 0, retirements = 0,
        zero = 0;
    Qty backsteps = 0, gaps = 0, halts = 0, eligible = 0, same = 0, nonrise = 0, temporary = 0,
        marks = 0;
    Qty last[3][2] = {{-1, -1}, {-1, -1}, {-1, -1}}, next = 0;
    Qty sampled[Samples]{};
    string error;
    std::unordered_map<Id, Order> orders;
    map<Qty, Level> ladder[2];
    std::deque<Tag> queue;
    map<std::pair<int, Qty>, Candidates> frozen;
    std::vector<Pending> pending;
    Budget audit;
    array<Fold, Samples> fold{};
    Qty round_lot = 0, same_mid = 0;
    array<array<Count, valuations.size()>, 2> benchmarks{};
    array<Count, recorded.size()> whole{};
    array<Count, splits.size()> policies{};
    array<Count, alternatives.size()> alignments{};
    array<Ending, Stops + 2> ends{};
    Direct service[3][2][2]{};
    Qty best(int side) const {
        if (ladder[side].empty())
            return 0;
        return side == 0 ? ladder[side].rbegin()->first : ladder[side].begin()->first;
    }
    bool trading() const { return live && operational; }
    bool valid() const { return trading() && best(0) > 0 && best(0) < best(1); }
    bool inside() const { return trading() && clock >= begin_clock && clock < stop; }
    Qty midpoint2() const { return best(0) + best(1); }
    // First price at which a full round lot is available cumulatively.
    // This second valuation never changes admission, labels or the flow grid.
    Qty cumulative(int s) const {
        Qty need = round_lot;
        require(need > 0, "missing lot size");
        if (s == 0) {
            for (auto i = ladder[s].rbegin(); i != ladder[s].rend(); ++i) {
                need -= i->second.volume;
                if (need <= 0)
                    return i->first;
            }
        } else {
            for (const auto &[price, level] : ladder[s]) {
                need -= level.volume;
                if (need <= 0)
                    return price;
            }
        }
        return 0;
    }
    void revalue(const Mark &all, const Tag &a, const Truth &y, const Envelope &flow,
                 const array<Range, valuations.size()> &ranges) {
        Qty bid = all.available ? cumulative(0) : 0;
        Qty ask = all.available ? cumulative(1) : 0;
        bool common = all.available && bid > 0 && bid < ask;
        Mark x{common, a.price, all.unit};
        Mark z{common, a.price, (a.side == 0 ? 1 : -1) * (bid + ask - 2 * a.price)};
        same_mid += common && x.unit == z.unit;
        for (std::size_t k = 0; k < ranges.size(); ++k) {
            benchmarks[0][k].record(ranges[k], y, x, flow);
            benchmarks[1][k].record(ranges[k], y, z, flow);
        }
    }
    void settle() {
        const auto &a = queue.front();
        // The tag is never part of the anonymous update vector at insertion.
        const auto &row = a.path->updates;
        require(a.index <= row.size(), "lost entry index");
        const Update *end = row.empty() ? nullptr : row.data() + row.size();
        const Update *begin = row.empty() ? nullptr : row.data() + a.index;
        Truth y = grade(begin, end, a.born, a.serial, a.size);
        y.signal.offset = a.born % second;
        Sequence unrestricted(a.older, a.size, Service::Unrestricted);
        Sequence mixed(a.older, a.size, Service::Mixed);
        Envelope all, crop;
        Options options;
        Qty first_trade = inf;
        for (auto p = begin; p != end; ++p) {
            auto j = p - begin;
            if (trade(p->event) && first_trade == inf)
                first_trade = j;
            Qty elapsed = p->t - a.born;
            require(elapsed >= 0 && elapsed < horizon, "late price change");
            if ((a.mask & 1) && horizon == 60 * second && y.signal.observed() &&
                reduction(p->event))
                options.add(j, elapsed, unrestricted.state.candidate());
            unrestricted.step(j, elapsed, p->event, p->size, y.signal);
            mixed.step(j, elapsed, p->event, p->size, y.signal);
            all.include(*p);
            if (!y.signal.observed() || j < y.signal.index)
                crop.include(*p);
        }
        auto f = unrestricted.finish(y.signal), m = mixed.finish(y.signal);
        auto end_id = y.signal.observed() ? Stops + (y.full_withdrawal ? 0 : 1)
                      : a.path->cause == Full && a.born + horizon > stop ? int(Close)
                                                                         : int(a.path->cause);
        Mark mark{a.born + horizon <= stop && a.epoch == epoch && valid(), a.price,
                  (a.side == 0 ? 1 : -1) * (midpoint2() - 2 * a.price)};
        if (a.mask & 1) {
            const auto length = begin == end ? 0 : end - begin;
            if (horizon == 60 * second) {
                auto replies = ends[end_id].code.record(options, y.signal, f);
                for (std::size_t i = 0; i < splits.size(); ++i)
                    policies[i].record(replies[i], y, mark, all);
                auto comparisons = alignment(options, first_trade, y.signal, f);
                for (std::size_t i = 0; i < alternatives.size(); ++i)
                    alignments[i].record(comparisons[i], y, mark, all);
                auto records = individual(
                    a.older, a.size, length,
                    [&](Qty j) {
                        const auto &e = begin[j];
                        return Change{e.event, e.size, e.t - a.born};
                    },
                    y.signal, !numeric);
                for (std::size_t k = 0; k < recorded.size(); ++k)
                    whole[k].record(records[k], y, mark, all);
                revalue(mark, a, y, all,
                        {f[Hidden], f[Status], f[OneSecond], replies[2], comparisons[0], f[Exact],
                         records[2]});
            }
            audit.add(f, y.size, mark);
            ends[end_id].record(y, all, f, m);
            marks += mark.available;
        }
        for (int j = 0; j < Samples; ++j)
            if (a.mask & (1 << j))
                fold[j].record(f, m, y, mark, all, crop);
        queue.pop_front();
    }
    void confirm() {
        for (auto z : pending) {
            auto it = ladder[z.side].find(z.price);
            if (it != ladder[z.side].end() &&
                orders.at(it->second.age.begin()->second).birth < z.birth)
                ++z.counter->strict;
        }
        pending.clear();
        frozen.clear();
    }
    void advance(Qty time) {
        if (time < clock)
            ++backsteps;
        if (time <= clock)
            return;
        confirm();
        // Mark before the first update at the deadline, even after withdrawal.
        while (!queue.empty() && (queue.front().born + horizon <= time || time >= stop))
            settle();
        clock = time;
    }
    void interrupt() {
        if (clock >= begin_clock && clock < stop)
            ++halts;
        ++epoch;
        if (!queue.empty())
            for (auto &l : ladder)
                for (auto &[p, x] : l)
                    x.stop(Halt);
    }
    int period() const {
        if (!trading())
            return -1;
        if (clock >= begin_clock && clock < stop)
            return 1;
        if (!numeric)
            return -1;
        if (clock >= market_open && opening && clock > opening && clock < begin_clock)
            return 0;
        if (clock >= stop && clock < stop + 300 * second)
            return 2;
        return -1;
    }
    Candidates &snapshot(int side, Qty price, const Level &l) {
        auto z = frozen.try_emplace({side, price});
        if (z.second)
            z.first->second = l.candidates(numeric);
        return z.first->second;
    }
    void compare(Level &l, Order &r, Id id, Qty size, Qty cost, bool printable, int segment,
                 Candidates &b) {
        const auto now = l.candidates(numeric);
        auto &count = service[segment][cost != 0][l.age.size() > 1];
        bool pass = now.age && now.age != id;
        ++count.n;
        count.qty += size;
        count.age += pass;
        count.born_open += r.birth >= market_open && r.birth < begin_clock;
        count.open_pass += pass && r.birth >= market_open && r.birth < begin_clock;
        count.pre_pass += pass && r.birth < market_open;
        count.post += pass && r.birth >= begin_clock;
        count.first_service += !r.served;
        count.first_service_pass += pass && !r.served;
        count.better += cost > 0;
        count.away_print += cost != 0 && printable;
        if (pass && orders.at(now.age).birth < r.birth)
            pending.push_back({r.side, r.price, r.birth, &count});
        if (numeric && now.rank) {
            count.rank += id != now.rank;
            count.both += pass && id != now.rank;
            count.split += now.age != now.rank;
        }
        if (!b.served) {
            count.first++;
            count.first_pass += pass;
            count.first_rank += numeric && now.rank && id != now.rank;
            if (numeric && b.rank) {
                ++count.eligible;
                count.time_age += id != b.age;
                count.time_rank += id != b.rank;
                count.prior += id != b.prior;
                count.price += id != b.price;
                count.skip += id != b.skip;
                count.last += id != b.last;
                count.disagree += b.price != b.skip;
            }
        }
        b.served = true;
    }
    void add(Id id, int side, Qty p, Qty amount, Source from = New, Qty previous = 0) {
        require(p > 0 && amount > 0, "invalid_insertion");
        auto &book = ladder[side];
        Qty seq = ++serial;
        ++adds;
        bool join = inside() && valid() && best(side) == p;
        bool strict = join && (from == New || from == PreviousBest);
        eligible += strict;
        int mask = 0;
        for (int k = 0; k < 3; ++k) {
            bool ok = k == Primary ? strict : k == Legacy ? join : join && from == New;
            if (ok && last[k][side] != clock / second) {
                last[k][side] = clock / second;
                mask |= 1 << k;
                ++sampled[k];
            }
        }
        if ((mask & 1) && clock >= next) {
            next = clock + horizon;
            mask |= 1 << Spaced;
            ++sampled[Spaced];
        }
        if (mask & (1 << Legacy)) {
            same += from == SamePrice;
            nonrise += from == SamePrice && amount <= previous;
            temporary += from == Temporary;
        }
        auto [it, new_price] = book.try_emplace(p);
        auto &l = it->second;
        if (period() >= 0)
            snapshot(side, p, l);
        if (new_price && book.size() > 10 && !queue.empty()) {
            auto x = side == 0 ? std::prev(book.end(), 11) : std::next(book.begin(), 10);
            if ((side == 0 && x->first < p) || (side == 1 && x->first > p))
                x->second.stop(Outside);
        }
        require(orders.emplace(id, Order{p, amount, seq, clock, side, false}).second,
                "duplicate_id");
        l.enter(id, seq, numeric);
        l.send({clock, seq, amount, 0, Action::Add});
        if (mask) {
            require(l.volume > 0, "empty_join");
            if (!l.path)
                l.path = std::make_shared<History>();
            queue.push_back({clock, p, amount, l.volume, seq, epoch, side, mask, from,
                             l.path->updates.size(), l.path});
        }
        l.volume += amount;
    }
    void reduce(Id id, Qty amount, Action kind, Qty px = 0, bool printable = true) {
        auto it = orders.find(id);
        require(it != orders.end(), "absent_id");
        auto &r = it->second;
        auto &book = ladder[r.side];
        auto pos = book.find(r.price);
        require(pos != book.end(), "missing_price");
        auto &l = pos->second;
        if (kind == Action::Retire) {
            amount = r.remaining;
            ++retirements;
        }
        if (kind == Action::Cancel)
            ++cancels;
        require(amount > 0 && amount <= r.remaining && amount <= l.volume, "bad_size");
        auto w = period();
        auto snap = w < 0 ? nullptr : &snapshot(r.side, r.price, l);
        Qty cost = 0;
        if (trade(kind)) {
            ++executions;
            ++trades;
            if (px)
                cost = (r.side == 0 ? 1 : -1) * (px - r.price);
            kind = cost ? Action::Other : Action::Ordinary;
            if (w >= 0)
                compare(l, r, id, amount, cost, printable, w, *snap);
            if (numeric && r.remaining > amount)
                l.service(id, trades, cost != 0);
            r.served = true;
        }
        l.send({clock, r.serial, amount, cost, kind});
        r.remaining -= amount;
        l.volume -= amount;
        if (!r.remaining) {
            l.remove(id, r.serial, numeric);
            orders.erase(it);
        }
        if (!l.volume) {
            require(l.age.empty(), "unbalanced_price");
            l.stop(Vanished);
            book.erase(pos);
        }
    }
    void replace(Id old_id, Id new_id, Qty p, Qty amount) {
        auto old = orders.at(old_id);
        // Test the quote before *either* leg of the native replacement.
        auto source = old.price == p
                          ? SamePrice
                          : (valid() && best(old.side) == p ? PreviousBest : Temporary);
        reduce(old_id, 0, Action::Retire);
        add(new_id, old.side, p, amount, source, old.remaining);
        ++replacements;
    }
    void finish() {
        if (clock < stop)
            advance(stop);
        confirm();
        require(queue.empty(), "unfinished_tags");
        map<std::pair<int, Qty>, Qty> total;
        for (auto &[key, x] : orders)
            total[{x.side, x.price}] += x.remaining;
        require(ladder[0].size() + ladder[1].size() == total.size(), "unused_levels");
        for (auto side : {0, 1})
            for (auto &[p, x] : ladder[side])
                require(total.at({side, p}) == x.volume, "volume_error");
        for (int i = 0; i < Samples; i++)
            require(sampled[i] == fold[i].cells[0][0].n, "cohort_mismatch");
        complete = true;
    }
    void emit(Output &out) const {
        auto status = !error.empty() ? error : !listed ? "absent" : !adds ? "inactive" : "ok";
        out.stocks << name << ',' << listing << ',' << status;
        for (auto v : {adds,
                       replacements,
                       modifies,
                       executions,
                       cancels,
                       retirements,
                       backsteps,
                       gaps,
                       halts,
                       Qty(orders.size()),
                       eligible,
                       sampled[Primary],
                       sampled[Legacy],
                       sampled[Adds],
                       sampled[Spaced],
                       same,
                       nonrise,
                       temporary,
                       marks,
                       zero})
            out.stocks << ',' << v;
        out.stocks << '\n';
        if (status != "ok")
            return;
        require(complete, "stock not reconciled");
        audit.write(name, fold[Primary].cells[0][Hidden], fold[Primary].cells[0][OneSecond],
                    out.requests);
        for (int j = 0; j < Samples; j++) {
            for (int mode : {0, 1})
                for (int k = 0; k < MethodCount; ++k) {
                    const auto &n = fold[j].cells[mode][k];
                    if (!n.n)
                        continue;
                    out.est << name << ',' << sample_name[j] << ','
                            << (mode == 0 ? "free" : "mixed") << ',' << method[k] << ',';
                    n.write(out.est);
                }
            for (int k = 0; k < Comparisons; k++) {
                const auto &x = fold[j].paired[k];
                if (!x.n)
                    continue;
                out.paired << name << ',' << sample_name[j] << ',' << pairs[k];
                x.write(out.paired);
            }
        }
        for (std::size_t k = 0; k < recorded.size(); ++k) {
            if (!whole[k].n)
                continue;
            out.est << name << ",primary,whole," << method[recorded[k]] << ',';
            whole[k].write(out.est);
        }
        for (std::size_t i = 0; i < splits.size(); ++i) {
            if (!policies[i].n)
                continue;
            out.est << name << ",primary,free," << splits[i] << ',';
            policies[i].write(out.est);
        }
        for (std::size_t i = 0; i < alternatives.size(); ++i) {
            if (!alignments[i].n)
                continue;
            out.est << name << ",primary,free," << alternatives[i] << ',';
            alignments[i].write(out.est);
        }
        for (int j = 0; j < 2; ++j)
            for (std::size_t k = 0; k < valuations.size(); ++k) {
                const auto &x = benchmarks[j][k];
                if (!x.n)
                    continue;
                out.marks << name << ',' << (j == 0 ? "all" : "cumulative") << ','
                          << valuations[k] << ',' << same_mid << ',';
                x.write(out.marks);
            }
        for (int k = 0; k < Stops + 2; ++k) {
            if (!ends[k].n)
                continue;
            out.ends << name << ','
                     << (k < Stops    ? endings[k]
                         : k == Stops ? "retired"
                                      : "reduced");
            ends[k].write(out.ends);
        }
        for (int w = 0; w < 3; w++)
            for (int d : {0, 1})
                for (int c : {0, 1}) {
                    const auto &x = service[w][d][c];
                    if (!x.n)
                        continue;
                    out.direct << name << ',' << w << ',' << d << ',' << c;
                    x.write(out.direct);
                }
    }
};
} // namespace withdraw
