// One-pass evaluation of displayed age and order exposure on native ITCH 5.0.
// Only cohort totals are written. No network or trading interfaces.
#include "price_intervals.hpp"
#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <fstream>
#include <map>
#include <memory>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>
#include <zlib.h>

using namespace queue_audit;
namespace {
using Byte = unsigned char;
using Bytes = const Byte *;
using Id = std::uint64_t;

void require(bool ok, const std::string &why) {
    if (!ok)
        throw std::runtime_error(why);
}
Id number(Bytes p, unsigned n) {
    Id x = 0;
    for (unsigned i = 0; i < n; ++i)
        x = x * 256 + p[i];
    return x;
}
std::string name_at(Bytes p) {
    std::string s(reinterpret_cast<const char *>(p), 8);
    while (!s.empty() && s.back() == ' ')
        s.pop_back();
    return s;
}
struct Order {
    Qty price, quantity, serial, stamp;
    bool received = false;
};
struct Level {
    Qty total = 0;
    std::map<Qty, Qty> births; // insertion serial -> arrival timestamp
    std::map<Id, Qty> rank;     // unsigned reference -> insertion serial, diagnostic only
};
using Ladder = std::map<Qty, Level, std::greater<Qty>>; // negative asks
struct ToConfirm {
    Qty key, born, quantity;
    Execution *counter;
};

struct Files {
    std::ofstream assets, events, details, stops, choices;
    explicit Files(const std::string &base)
        : assets(base + "/symbols.csv"), events(base + "/events.csv"), details(base + "/tags.csv"),
          stops(base + "/exposures.csv"), choices(base + "/sampling.csv") {
        choices << "symbol,selection,different";
        Alternative::header(choices);
        choices << '\n';
        require(assets && events && details && stops && choices, "cannot create result files");
        assets << "symbol,state,adds,execs,replacements,cancels,deletes,hidden,actions,crosses,"
                  "backsteps,open_orders,eligible_joins,tags,missing_minutes,minutes,one_price_"
                  "replaces,"
                  "broken_matches,round_lot,category,opening_cross,early_eligible,early_tags,"
                  "same_price_bypass_times\n";
        events << "symbol,different,inherited,depth_group,phase";
        Execution::header(events);
        events << '\n';
        details << "symbol,different,inherited";
        TagStats::header(details);
        details << '\n';
        stops << "symbol,design,ending,different";
        Summary::header(stops);
        stops << '\n';
    }
    void close() {
        for (auto *f : {&assets, &events, &details, &stops, &choices}) {
            f->close();
            require(f->good(), "failed to flush results");
        }
    }
};

struct Book {
    const std::string symbol;
    const Qty start, end;
    bool listed = false, trading = false, operational = true;
    std::string fault;
    char category = '-';
    Qty clock = 0, serial = 0, next_minute, phase_id = 0, last_buy = -1, last_sell = -1,
        first_regular = 0;
    Qty opening_stamp = 0, early_eligible = 0, early_tags = 0;
    Qty early_bid = -1, early_ask = -1;
    std::unordered_set<Qty> bypass_times;
    Qty executions = 0, replacements = 0, cancels = 0, deletes = 0, hidden = 0, actions = 0,
        crosses = 0;
    Qty backsteps = 0, joins = 0, sampled = 0, missing = 0, slots = 0, same_replace = 0, broken = 0,
        lot = 0;
    std::unordered_map<Id, Order> orders;
    Ladder bids, asks;
    std::deque<Probe> probes; // stable references on append, ordered by scheduled expiry
    std::unordered_map<Qty, std::vector<Probe *>> active;
    std::vector<ToConfirm> pending;
    TagStats tags[2][2];
    Sampling sampling;
    Summary ending[design_count][endings][2];
    Execution direct[2][2][4][3]; // exception, inherited queue, order count, time of day

    Book(std::string s, Qty a, Qty b) : symbol(std::move(s)), start(a), end(b), next_minute(a) {}
    Ladder &side(Qty k) { return k > 0 ? bids : asks; }
    bool live() const { return trading && operational; }
    bool inside() const { return clock >= start && clock < end && live(); }
    bool valid() const {
        return live() && !bids.empty() && !asks.empty() &&
               bids.begin()->first < -asks.begin()->first;
    }
    double midpoint() const { return 0.5 * (bids.begin()->first - asks.begin()->first); }
    void confirm() {
        for (auto &p : pending) {
            const auto &book = side(p.key);
            auto it = book.find(p.key);
            if (it != book.end() && it->second.births.begin()->second < p.born) {
                ++p.counter->strict;
                p.counter->strict_qty += p.quantity;
            }
        }
        pending.clear();
    }
    void insert(Design mode, Qty key, Qty t, Qty seq, Qty q, Qty s) {
        probes.emplace_back(mode, key, t, seq, phase_id, q, s);
        active[key].push_back(&probes.back());
    }
    void shorten(Qty key, Qty now, Ending reason) {
        sampling.stop(key);
        const auto it = active.find(key);
        if (it == active.end())
            return;
        for (auto probe : it->second)
            probe->stop(now, reason);
        active.erase(it);
    }
    void barrier() {
        sampling.flush();
        if (!inside() && active.empty()) {
            ++phase_id;
            return;
        }
        for (auto &z : active)
            for (auto p : z.second)
                p->stop(clock, interrupt);
        active.clear();
        ++phase_id;
    }
    void finish_one() {
        Probe &p = probes.front();
        const Qty due = p.insert + 60 * second;
        if (p.active) {
            auto a = active.find(p.key);
            require(a != active.end(), "missing active price");
            auto &v = a->second;
            auto k = std::find(v.begin(), v.end(), &p);
            require(k != v.end(), "missing live probe");
            v.erase(k);
            if (v.empty())
                active.erase(a);
            p.stop(std::min(due, end), due <= end ? horizon : session);
        }
        const bool different = p.flow.flagged();
        if (p.early) {
            tags[different][p.inherited].opening.record(p);
            probes.pop_front();
            return;
        }
        ending[p.design][p.ending][different].record(p);
        if (p.design == tag) {
            if (start == continuous_start && opening_stamp && p.insert > opening_stamp &&
                p.insert < continuous_start + 300 * second)
                tags[different][p.inherited].following.record(p);
            bool ok = due <= end && p.epoch == phase_id && valid();
            tags[different][p.inherited].record(p, ok, ok ? midpoint() : 0.);
        }
        probes.pop_front();
    }
    void advance(Qty t) {
        if (t < clock)
            ++backsteps;
        if (t <= clock)
            return; // native file order always breaks ties
        confirm();
        // Deadlines and grid entries see the book just before this time.
        if (clock < end) {
            if (t >= end)
                sampling.flush();
            while (next_minute < end && next_minute <= t) {
                while (!probes.empty() && probes.front().insert + 60 * second <= next_minute)
                    finish_one();
                slots += 2;
                if (valid()) {
                    for (auto *l : {&bids, &asks})
                        insert(grid, l->begin()->first, next_minute, serial + 1,
                               l->begin()->second.total, 0);
                } else
                    missing += 2;
                next_minute += 60 * second;
            }
            while (!probes.empty() && (t >= end || probes.front().insert + 60 * second <= t))
                finish_one();
        }
        if (!first_regular && t >= continuous_start)
            first_regular = serial + 1;
        clock = t;
    }
    void changed(Qty key, Qty id, Event event, Qty size, Qty depth, bool bypass = false,
                 Qty diff = 0) {
        auto it = active.find(key);
        if (it == active.end())
            return;
        auto &group = it->second;
        group.erase(std::remove_if(group.begin(), group.end(),
                                   [&](Probe *p) {
                                       p->observe(clock, id, event, size, depth, bypass, diff);
                                       return !p->active;
                                   }),
                    group.end());
        if (group.empty())
            active.erase(it);
    }
    void add(Id ref, Qty key, Qty size) {
        require(key && size > 0, "bad add");
        auto &l = side(key);
        const auto arrival = ++serial;
        const bool warm = start == continuous_start && opening_stamp && clock > opening_stamp &&
                          clock >= market_open && clock < start;
        const bool early_join = warm && valid() && l.begin()->first == key;
        const bool join = inside() && valid() && l.begin()->first == key;
        bool sample = false;
        Qty previous = 0;
        bool early = false;
        if (early_join) {
            ++early_eligible;
            auto &last = key > 0 ? early_bid : early_ask;
            if (clock / second != last) {
                last = clock / second;
                early = true;
                previous = l.begin()->second.total;
            }
        }
        if (join) {
            ++joins;
            auto &last = key > 0 ? last_buy : last_sell;
            if (clock / second != last) {
                sample = true;
                last = clock / second;
                previous = l.begin()->second.total;
                insert(join_marker, key, clock, arrival, previous, 0);
            }
        }
        require(orders.emplace(ref, Order{key, size, arrival, clock}).second,
                "duplicate active id");
        auto z = l.try_emplace(key);
        auto &level = z.first->second;
        level.total += size;
        level.births.emplace(arrival, clock);
        require(level.rank.emplace(ref, arrival).second, "reference inventory error");
        if (z.second && l.size() > 10 && (!active.empty() || sampling.active())) {
            // Only the former tenth price can leave after a single addition.
            auto at = l.begin();
            std::advance(at, 10);
            if (at->first != key)
                shorten(at->first, clock, exit_band);
        }
        const int mask = join ? sampling.label(key, clock) : 0;
        require((mask & 1) == int(sample), "join sampling disagreement");
        sampling.record(key, clock, arrival, Event::add, size, level.total, mask);
        changed(key, arrival, Event::add, size, level.total);
        if (sample || early) {
            require(valid() && level.total == previous + size, "unreconciled sampled join");
            early_tags += early;
            sampled += sample;
            insert(tag, key, clock, arrival, previous, size);
            probes.back().inherited = level.births.begin()->second < continuous_start;
            probes.back().early = early;
        }
    }
    Qty reduce(Id ref, Qty size, char k, Qty price = 0, bool printable = true) {
        auto at = orders.find(ref);
        require(at != orders.end(), "unknown order");
        auto &x = at->second;
        const Qty key = x.price;
        auto &l = side(key);
        auto level_it = l.find(key);
        require(level_it != l.end(), "missing level");
        auto &level = level_it->second;
        if (k == 'D' || k == 'U') {
            size = x.quantity;
            ++deletes;
        }
        if (k == 'X')
            ++cancels;
        require(size > 0 && size <= x.quantity && size <= level.total, "invalid decrement");
        const bool trade = k == 'E' || k == 'C';
        const Qty diff = k == 'C' ? (price - std::abs(key)) * (key > 0 ? 1 : -1) : 0;
        const bool passed = level.births.begin()->first < x.serial;
        if (trade) {
            ++executions;
            if (inside()) {
                if (passed && !diff)
                    bypass_times.insert(x.stamp);
                auto n = level.births.size();
                int group = n == 1 ? 0 : n == 2 ? 1 : n <= 5 ? 2 : 3;
                int phase = clock < start + 3600 * second  ? 0
                            : clock >= end - 3600 * second ? 2
                                                           : 1;
                bool inherited = level.births.begin()->second < continuous_start;
                auto &count = direct[diff != 0][inherited][group][phase];
                auto post =
                    first_regular ? level.births.lower_bound(first_regular) : level.births.end();
                count.timing(x.stamp, passed, post != level.births.end() && post->first < x.serial,
                             size);
                // Compare the two heads without assuming sequential numbering.
                count.candidates(level.births.begin()->first, level.rank.begin()->second,
                                 x.serial, !x.received);
                bool strictly_older = level.births.begin()->second < x.stamp;
                count.record(size, passed, k == 'C', printable, diff, strictly_older);
                if (strictly_older)
                    pending.push_back({key, x.stamp, size, &count});
            }
            x.received = true;
        }
        level.total -= size;
        x.quantity -= size;
        Event event = trade ? (diff ? Event::different : Event::ordinary) : Event::cancel;
        sampling.record(key, clock, x.serial, event, size, level.total);
        changed(key, x.serial, event, size, level.total, passed, diff);
        if (!x.quantity) {
            require(level.births.erase(x.serial) == 1, "age inventory error");
            require(level.rank.erase(ref) == 1, "missing reference rank");
            orders.erase(at);
        }
        if (!level.total) {
            require(level.births.empty() && level.rank.empty(), "level not empty");
            l.erase(level_it);
        }
        return key;
    }
    void validate() {
        if (clock < end)
            advance(end);
        confirm();
        require(probes.empty() && active.empty(), "open probe at exit");
        require(slots == 2 * ((end - start) / (60 * second)), "incorrect clock grid");
        Qty recorded = 0;
        for (auto &group : tags)
            for (auto &a : group)
                recorded += a.core.n;
        require(sampled == recorded, "sampling mismatch");
        auto &all = sampling.counts[4];
        require(all[0].n + all[1].n == joins, "all-join mismatch");
        std::map<Qty, Qty> totals;
        for (const auto &pair : orders)
            totals[pair.second.price] += pair.second.quantity;
        for (auto *l : {&bids, &asks})
            for (const auto &kv : *l)
                require(totals.at(kv.first) == kv.second.total, "closing depth mismatch");
        require(totals.size() == bids.size() + asks.size(), "closing inventory");
    }
    void write(Files &out) {
        const std::string status = !listed          ? "absent"
                                   : !fault.empty() ? fault
                                   : broken         ? "broken_trade"
                                   : serial == 0    ? "no_activity"
                                                    : "ok";
        out.assets << symbol << ',' << status << ',' << serial << ',' << executions << ','
                   << replacements << ',' << cancels << ',' << deletes << ',' << hidden << ','
                   << actions << ',' << crosses << ',' << backsteps << ',' << orders.size() << ','
                   << joins << ',' << sampled << ',' << missing << ',' << slots << ','
                   << same_replace << ',' << broken << ',' << lot << ',' << category << ','
                   << int(opening_stamp != 0) << ',' << early_eligible << ',' << early_tags
                   << ',' << bypass_times.size() << '\n';
        if (status != "ok")
            return;
        for (int z = 0; z < 2; ++z) {
            for (std::size_t k = 0; k < clocks.size(); ++k) {
                out.choices << symbol << ',' << clocks[k] << ',' << z;
                sampling.counts[k][z].write(out.choices);
                out.choices << '\n';
            }
            for (int inherited = 0; inherited < 2; ++inherited) {
                out.details << symbol << ',' << z << ',' << inherited;
                tags[z][inherited].write(out.details);
                out.details << '\n';
                for (int depth = 0; depth < 4; ++depth)
                    for (int phase = 0; phase < 3; ++phase) {
                        const auto &c = direct[z][inherited][depth][phase];
                        if (!c.n)
                            continue;
                        out.events << symbol << ',' << z << ',' << inherited << ',' << depth << ','
                                   << phase;
                        c.write(out.events);
                        out.events << '\n';
                    }
            }
            for (int d = 0; d < design_count; ++d)
                for (int h = 0; h < endings; ++h) {
                    const auto &c = ending[d][h][z];
                    if (!c.n)
                        continue;
                    out.stops << symbol << ',' << designs[d] << ',' << ends[h] << ',' << z;
                    c.write(out.stops);
                    out.stops << '\n';
                }
        }
    }
};

class Reader {
    std::map<std::string, std::unique_ptr<Book>> books;
    std::array<Book *, 65536> locate{};
    std::unordered_map<Id, Book *> matches;
    std::vector<Id> broken;
    bool started = false, opened = false, closed = false, finished = false;
    Qty frames = 0;

  public:
    Reader(int argc, char **argv) {
        Qty a = std::stoll(argv[3]), b = std::stoll(argv[4]);
        require(a >= 0 && a < b && b <= 86400 && (b - a) % 60 == 0, "invalid clock");
        for (int i = 5; i < argc; ++i) {
            std::string s = argv[i];
            require(!s.empty() &&
                        s.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZ") == std::string::npos,
                    "invalid stock name");
            require(books.emplace(s, std::make_unique<Book>(s, a * second, b * second)).second,
                    "duplicate stock name");
        }
    }
    void handle(Bytes p, unsigned n) {
        require(n >= 11 && !finished, "invalid framing or data after end");
        ++frames;
        auto loc = number(p + 1, 2);
        char k = p[0];
        if (k == 'S') {
            require(n == 12, "system event");
            started |= p[11] == 'O';
            opened |= p[11] == 'Q';
            closed |= p[11] == 'M';
            finished = p[11] == 'C';
            return;
        }
        if (k == 'B') {
            require(n == 19, "trade break");
            broken.push_back(number(p + 11, 8));
            return;
        }
        if (k == 'R') {
            require(n >= 25 && loc && !locate[loc], "directory format");
            auto z = books.find(name_at(p + 11));
            if (z != books.end()) {
                auto b = z->second.get();
                require(!b->listed, "duplicate stock assignment");
                b->listed = true;
                b->lot = number(p + 21, 4);
                b->category = char(p[19]);
                locate[loc] = b;
            }
            return;
        }
        auto ptr = locate[loc];
        if (!ptr || !ptr->fault.empty())
            return;
        auto &b = *ptr;
        b.advance(number(p + 5, 6));
        if (k == 'H' || k == 'h' || k == 'Q') {
            require(n >= 21, "trading action");
            b.barrier();
            if (k == 'H') {
                b.trading = p[19] == 'T';
                ++b.actions;
            }
            if (k == 'h') {
                b.operational = p[20] == 'T';
                ++b.actions;
            }
            if (k == 'Q') {
                require(n == 40, "cross format");
                ++b.crosses;
                if (p[39] == 'O') {
                    require(!b.opening_stamp, "duplicate opening cross");
                    b.opening_stamp = b.clock;
                }
            }
        } else if (k == 'P') {
            ++b.hidden;
        } else if (k == 'A' || k == 'F') {
            require(n == (k == 'A' ? 36U : 40U) && name_at(p + 24) == b.symbol &&
                        (p[19] == 'B' || p[19] == 'S'),
                    "add format");
            const Qty side = p[19] == 'B' ? 1 : -1;
            b.add(number(p + 11, 8), side * Qty(number(p + 32, 4)), number(p + 20, 4));
        } else if (k == 'U') {
            require(n == 35, "replacement format");
            const Qty old = b.reduce(number(p + 11, 8), 0, 'U');
            const Qty next = (old > 0 ? 1 : -1) * Qty(number(p + 31, 4));
            b.add(number(p + 19, 8), next, number(p + 27, 4));
            ++b.replacements;
            b.same_replace += old == next;
        } else if (k == 'D' || k == 'X') {
            require(n == (k == 'D' ? 19U : 23U), "cancel format");
            b.reduce(number(p + 11, 8), k == 'D' ? 0 : number(p + 19, 4), k);
        } else if (k == 'E' || k == 'C') {
            require(n == (k == 'E' ? 31U : 36U), "execution format");
            require(k == 'E' || (p[31] == 'N' || p[31] == 'Y'), "unknown printability");
            b.reduce(number(p + 11, 8), number(p + 19, 4), k, k == 'C' ? number(p + 32, 4) : 0,
                     k == 'E' || p[31] == 'Y');
            auto match = number(p + 23, 8);
            auto used = matches.emplace(match, &b);
            require(used.second || used.first->second == &b, "match refers to multiple stocks");
        } else {
            // Security-specific administrative messages never change displayed size.
            require(std::string("YLFKJNIWV").find(k) != std::string::npos,
                    std::string("unrecognized stock message ") + k);
        }
    }
    void close(Files &out) {
        require(started && opened && closed && finished, "missing system marker");
        for (Id id : broken) {
            auto z = matches.find(id);
            if (z != matches.end())
                ++z->second->broken;
        }
        for (auto &pair : books) {
            pair.second->validate();
            pair.second->write(out);
        }
        std::cout << frames << ',' << broken.size() << '\n';
    }
};
} // namespace

int main(int argc, char **argv) {
    try {
        require(argc >= 6, "usage: replay input.gz output-dir start-sec end-sec symbol ...");
        Reader reader(argc, argv);
        Files output(argv[2]);
        auto f = gzopen(argv[1], "rb");
        require(f != nullptr, "unreadable ITCH");
        gzbuffer(f, 1 << 20);
        std::vector<Byte> buf(4 << 20);
        std::size_t have = 0;
        while (true) {
            int n = gzread(f, buf.data() + have, static_cast<unsigned>(buf.size() - have));
            require(n >= 0, "gzip integrity failure");
            if (!n)
                break;
            have += n;
            std::size_t pos = 0;
            while (have >= pos + 2) {
                unsigned len = static_cast<unsigned>(number(buf.data() + pos, 2));
                require(len >= 11 && len <= 512, "bad frame length");
                if (have < pos + len + 2)
                    break;
                reader.handle(buf.data() + pos + 2, len);
                pos += len + 2;
            }
            have -= pos;
            std::memmove(buf.data(), buf.data() + pos, have);
        }
        require(!have && gzclose(f) == Z_OK, "incomplete ITCH");
        reader.close(output);
        output.close();
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
