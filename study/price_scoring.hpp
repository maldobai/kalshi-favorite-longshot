// Aggregation only. The decisions are functions of Flow in price_model.hpp.
#pragma once
#include "price_model.hpp"
#include <cmath>
#include <iomanip>
#include <iostream>
#include <string>

namespace queue_audit {
enum Design { tag, grid, join_marker, design_count };
enum Ending { horizon, withdraw, empty, exit_band, interrupt, session, endings };
constexpr Qty continuous_start = 34500 * second;
constexpr Qty market_open = 34200 * second;
constexpr std::array<const char *, design_count> designs{"tag", "minute", "join"};
constexpr std::array<const char *, endings> ends{"full", "withdrawal", "depletion",
                                                 "exit", "interrupt",  "close"};

struct Probe {
    Design design;
    Qty key, insert, arrival, epoch;
    Flow flow;
    bool hit = false, older = false, later = false, older_diff = false, later_diff = false;
    bool later_ordinary = false;
    bool active = true, inherited = false, early = false;
    Ending ending = horizon;
    Qty duration = 0, first_difference = 0;

    Probe(Design mode, Qty price, Qty start, Qty serial, Qty generation, Qty ahead, Qty size)
        : design(mode), key(price), insert(start), arrival(serial), epoch(generation),
          flow(ahead, size) {}
    void stop(Qty now, Ending why) {
        ending = why;
        active = false;
        duration = now - insert;
    }
    // A marker sits just before the serial in arrival. It is not an order.
    void observe(Qty now, Qty serial, Event event, Qty size, Qty depth, bool bypass, Qty diff) {
        if (design == tag && serial == arrival && event == Event::cancel) {
            stop(now, withdraw);
            return;
        }
        if (event == Event::ordinary || event == Event::different) {
            if (design != tag) {
                hit |= (serial >= arrival);
            } else if (!hit) {
                if (serial == arrival) {
                    hit = true;
                    older = bypass;
                    older_diff = bypass && diff;
                    first_difference = diff;
                } else if (serial > arrival) {
                    later = true;
                    later_diff |= (diff != 0);
                    later_ordinary |= (diff == 0);
                }
            }
        }
        flow.step(event, size, now - insert);
        if (flow.depth != depth)
            throw std::logic_error("exposure accounting");
        if (!depth)
            stop(now, empty);
    }
};

struct Score {
    Qty open = 0, fp = 0, fn = 0, conflict = 0;
    void record(Bound x, bool hit) {
        open += x.open();
        fp += x.wrong(hit) && !hit;
        fn += x.wrong(hit) && hit;
        conflict += x.conflict();
    }
    static void header(std::ostream &o, const std::string &name) {
        for (auto k : {"open", "fp", "fn", "conflict"})
            o << ',' << name << '_' << k;
    }
    void write(std::ostream &o) const {
        o << ',' << open << ',' << fp << ',' << fn << ',' << conflict;
    }
};

struct Contrast {
    Qty correct = 0, wrong = 0, reopened = 0, flips = 0;
    void record(Bound a, Bound b, bool hit) {
        if (a.open() && !b.open()) {
            wrong += b.wrong(hit);
            correct += !b.wrong(hit);
        }
        reopened += !a.open() && b.open();
        flips += !a.open() && !b.open() && a.yes != b.yes;
    }
    static void header(std::ostream &o, const std::string &name) {
        for (auto k : {"correct", "wrong", "reopened", "flips"})
            o << ',' << name << '_' << k;
    }
    void write(std::ostream &o) const {
        o << ',' << correct << ',' << wrong << ',' << reopened << ',' << flips;
    }
};

struct Summary {
    Qty n = 0, traded = 0, hit = 0;
    Score e, p;
    Contrast changes;
    void record(const Probe &x) {
        ++n;
        traded += x.flow.trades > 0;
        hit += x.hit;
        Bound a = x.flow.endpoint(), b = x.flow.path();
        e.record(a, x.hit);
        p.record(b, x.hit);
        changes.record(a, b, x.hit);
    }
    static void header(std::ostream &o) {
        o << ",n,traded,hit";
        Score::header(o, "E");
        Score::header(o, "P");
        Contrast::header(o, "EP");
    }
    void write(std::ostream &o) const {
        o << ',' << n << ',' << traded << ',' << hit;
        e.write(o);
        p.write(o);
        changes.write(o);
    }
};

// Extra insertion cohorts are kept separate from every primary denominator.
struct Window {
    Qty n = 0, traded = 0, hit = 0, older = 0, later = 0;
    std::array<Score, 4> scores{};
    static constexpr std::array<Method, 4> methods{E, P, mixedE, mixedP};
    void record(const Probe &p) {
        const auto d = p.flow.classify();
        ++n;
        traded += p.flow.trades > 0;
        hit += p.hit;
        older += p.older;
        later += p.later_ordinary;
        for (std::size_t i = 0; i < methods.size(); ++i)
            scores[i].record(d[methods[i]], p.hit);
    }
    static void header(std::ostream &o, const std::string &prefix) {
        for (auto k : {"n", "traded", "hit", "older", "later_ordinary"})
            o << ',' << prefix << k;
        for (auto m : methods)
            Score::header(o, prefix + method_names[m]);
    }
    void write(std::ostream &o) const {
        o << ',' << n << ',' << traded << ',' << hit << ',' << older << ',' << later;
        for (const auto &x : scores)
            x.write(o);
    }
};

struct TagStats {
    Window opening, following;
    Summary core;
    std::array<Score, method_count> scores{};
    std::array<Score, widths_ms.size()> timed{};
    std::array<Score, record_names.size()> indivisible{};
    Contrast flag_pair, mixed_pair, refine_mixed;
    Qty older = 0, later = 0, older_diff = 0, later_diff = 0, later_ordinary = 0, price_hits = 0;
    Qty pure_invalid = 0, mixed_invalid = 0, amount_forced = 0, epochs = 0;
    Qty new_yes = 0, new_no = 0, errors_yes = 0, errors_no = 0;
    Qty markable = 0, marked_hits = 0, mark_traded = 0;
    double weight = 0, repricing = 0;
    std::array<double, method_count> open_value{}, wrong_value{};

    void record(const Probe &x, bool covered, double midpoint) {
        const auto &v = x.flow;
        core.record(x);
        const auto results = v.classify();
        for (int k = 0; k < method_count; ++k)
            scores[k].record(results[k], x.hit);
        for (std::size_t i = 0; i < timed.size(); ++i)
            timed[i].record(v.bucket(i), x.hit);
        const auto unit = v.indivisible(results);
        if ((x.hit && !unit[0].possible) || (!x.hit && unit[1].yes))
            throw std::logic_error("single-order inventory implication");
        for (std::size_t i = 0; i < indivisible.size(); ++i)
            indivisible[i].record(unit[i], x.hit);
        flag_pair.record(results[flagE], results[flagP], x.hit);
        mixed_pair.record(results[mixedE], results[mixedP], x.hit);
        refine_mixed.record(results[flagP], results[mixedP], x.hit);
        if (results[E].open() && !results[P].open()) {
            if (results[P].yes) {
                ++new_yes;
                errors_yes += !x.hit;
            } else {
                ++new_no;
                errors_no += x.hit;
            }
        }
        // A first-fill mistake requires a bypass by the tag or by a later
        // arrival. An inversion wholly inside the older group is insufficient.
        if ((!x.hit && results[P].yes && !x.later) || (x.hit && !results[P].possible && !x.older) ||
            (!x.hit && results[mixedP].yes && !x.later_ordinary) ||
            (x.hit && !results[mixedP].possible && (!x.older || x.older_diff)))
            throw std::logic_error("unexplained first-fill implication");
        later_ordinary += x.later_ordinary;
        older += x.older;
        later += x.later;
        older_diff += x.older_diff;
        later_diff += x.later_diff;
        price_hits += x.first_difference != 0;
        pure_invalid += !v.pure.valid;
        mixed_invalid += !v.mixed.valid;
        amount_forced += v.depth < v.s;
        epochs += x.duration;
        if (v.depth < v.s && !x.hit)
            throw std::logic_error("unfilled tag does not fit");
        if (covered) {
            ++markable;
            marked_hits += x.hit;
            mark_traded += v.trades > 0;
            const double px = double(std::abs(x.key));
            const double value = 10000 * std::abs(midpoint - px) / px;
            weight += value;
            repricing += 10000 * std::abs(double(x.first_difference)) / px;
            for (int k = 0; k < method_count; ++k) {
                if (results[k].open())
                    open_value[k] += value;
                if (results[k].wrong(x.hit))
                    wrong_value[k] += value;
            }
        }
    }
    static void header(std::ostream &o) {
        Summary::header(o);
        o << ",older,later,older_diff,later_diff,later_ordinary,price_hits,pure_invalid,mixed_"
             "invalid,amount_forced,duration_ns"
             ",new_yes,new_no,errors_yes,errors_no";
        for (int k = 2; k < method_count; ++k)
            Score::header(o, method_names[k]);
        for (auto k : {"flag", "mixed", "refine"})
            Contrast::header(o, k);
        for (auto b : widths_ms)
            Score::header(o, "ms" + std::to_string(b));
        for (auto k : record_names)
            Score::header(o, k);
        Window::header(o, "pre5_");
        Window::header(o, "post5_");
        o << ",markable,marked_hits,mark_traded,weight,repricing";
        for (auto name : method_names)
            o << ',' << name << "_open_bp," << name << "_wrong_bp";
    }
    void write(std::ostream &o) const {
        core.write(o);
        for (Qty k :
             {older, later, older_diff, later_diff, later_ordinary, price_hits, pure_invalid,
              mixed_invalid, amount_forced, epochs, new_yes, new_no, errors_yes, errors_no})
            o << ',' << k;
        for (int k = 2; k < method_count; ++k)
            scores[k].write(o);
        flag_pair.write(o);
        mixed_pair.write(o);
        refine_mixed.write(o);
        for (const auto &s : timed)
            s.write(o);
        for (const auto &s : indivisible)
            s.write(o);
        opening.write(o);
        following.write(o);
        o << ',' << markable << ',' << marked_hits << ',' << mark_traded << ',' << std::fixed
          << std::setprecision(8) << weight << ',' << repricing;
        for (int k = 0; k < method_count; ++k)
            o << ',' << open_value[k] << ',' << wrong_value[k];
    }
};

struct Execution {
    Qty n = 0, qty = 0, bypass = 0, passed_qty = 0, strict = 0, strict_qty = 0;
    Qty visible_print = 0, more = 0, less = 0, cent = 0, explicit_price = 0, prior_born = 0;
    Qty age_violations_print = 0, ordered_imbalance = 0;
    Qty premarket = 0, opening = 0, pre_pass = 0, open_pass = 0, regular_pass = 0;
    Qty later_than_fresh = 0, later_than_fresh_qty = 0;
    Qty shared_miss = 0, display_only = 0, reference_only = 0, neither = 0;
    Qty first = 0, first_pass = 0, first_ref_miss = 0;
    Qty opening_second = 0, pass_second = 0, half_minute = 0, pass_half = 0;
    void candidates(Qty display, Qty reference, Qty served, bool initial) {
        if (initial) {
            ++first;
            first_pass += served != display;
            first_ref_miss += served != reference;
        }
        if (display == reference)
            shared_miss += served != display;
        else if (served == display)
            ++display_only;
        else if (served == reference)
            ++reference_only;
        else
            ++neither;
    }
    void timing(Qty stamp, bool passed, bool post, Qty size) {
        if (stamp < market_open) {
            ++premarket;
            pre_pass += passed;
        } else if (stamp < continuous_start) {
            ++opening;
            open_pass += passed;
            if (stamp < market_open + 30 * second) {
                ++half_minute;
                pass_half += passed;
            }
            if (stamp < market_open + second) {
                ++opening_second;
                pass_second += passed;
            }
        } else
            regular_pass += passed;
        if (post) {
            ++later_than_fresh;
            later_than_fresh_qty += size;
        }
    }
    void record(Qty size, bool pass, bool priced, bool printed, Qty diff, bool older_at_entry) {
        ++n;
        qty += size;
        if (pass) {
            ++bypass;
            passed_qty += size;
        }
        prior_born += older_at_entry;
        explicit_price += priced;
        visible_print += printed;
        more += diff > 0;
        less += diff < 0;
        cent += std::abs(diff) == 100;
        age_violations_print += printed && pass;
        ordered_imbalance += std::abs(diff) * size;
    }
    static void header(std::ostream &o) {
        o << ",n,quantity,bypasses,bypass_qty,strict,strict_qty,printed,more_aggressive,less_"
             "aggressive,"
             "one_cent,explicit_price,strictly_older,printed_bypasses,absolute_price_units,"
             "premarket,opening,pre_pass,open_pass,regular_pass,post_pass,post_pass_qty,"
             "shared_miss,display_only,reference_only,neither,first_exec,first_pass,first_ref_miss,"
             "opening_second,pass_second,half_minute,pass_half";
    }
    void write(std::ostream &o) const {
        for (Qty n0 : {n,
                       qty,
                       bypass,
                       passed_qty,
                       strict,
                       strict_qty,
                       visible_print,
                       more,
                       less,
                       cent,
                       explicit_price,
                       prior_born,
                       age_violations_print,
                       ordered_imbalance,
                       premarket,
                       opening,
                       pre_pass,
                       open_pass,
                       regular_pass,
                       later_than_fresh,
                       later_than_fresh_qty,
                       shared_miss,
                       display_only,
                       reference_only,
                       neither,
                       first,
                       first_pass,
                       first_ref_miss,
                       opening_second,
                       pass_second,
                       half_minute,
                       pass_half})
            o << ',' << n0;
    }
};
} // namespace queue_audit
