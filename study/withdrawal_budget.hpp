// Post-trade request experiment. The ordering can consult only the
// unrestricted unlinked width, the public mark and submitted notional.
#pragma once
#include "withdrawal_score.hpp"
#include <numeric>
namespace withdraw {
struct Request {
    Qty lo, hi, next_lo, next_hi, notional;
    Qty width() const { return hi - lo; }
};
struct Budget {
    std::vector<Request> cases;
    void add(const Grid &free, Qty size, Mark m) {
        if (!m.available)
            return;
        auto a = safe(free[Hidden], size), b = safe(free[OneSecond], size);
        require(a.low <= b.low && b.high <= a.high, "disclosure nesting");
        if (a.low == a.high || !m.unit)
            return;
        Qty v = m.unit;
        cases.push_back({min(v * a.low, v * a.high), max(v * a.low, v * a.high),
                         min(v * b.low, v * b.high), max(v * b.low, v * b.high), m.price * size});
    }
    static void header(std::ostream &out) {
        out << "symbol,pct,days,marked,uncertain,requested,notional,unlinked_width,one_s_width,"
               "ideal_width,uniform_width,largest_width,notional_width,largest_left,largest_"
               "right,"
               "notional_left,notional_right,largest_cert,notional_cert,largest_wrong,notional_"
               "wrong\n";
    }
    struct Reduction {
        Qty left = 0, right = 0, cap = 0;
        void include(const Request &r) {
            accumulate(left, r.next_lo - r.lo);
            accumulate(right, r.hi - r.next_hi);
            accumulate(cap, r.width());
        }
        Qty lo(const Count &x) const { return x.left + left; }
        Qty hi(const Count &x) const { return x.right - right; }
        Qty width(const Count &x) const { return hi(x) - lo(x); }
        bool cert(const Count &x) const { return lo(x) > 0 || hi(x) < 0; }
        bool wrong(const Count &x) const {
            return (lo(x) > 0 && x.actual <= 0) || (hi(x) < 0 && x.actual >= 0);
        }
    };
    void write(const string &symbol, const Count &before, const Count &after,
               std::ostream &out) const {
        if (!before.marked)
            return;
        std::vector<size_t> wide(cases.size()), big(cases.size());
        std::iota(wide.begin(), wide.end(), size_t(0));
        big = wide;
        // All tags have the same horizon and leave the evaluation queue in
        // submission order. Ties are broken without using the replies.
        std::stable_sort(wide.begin(), wide.end(),
                         [&](auto i, auto j) { return cases[i].width() > cases[j].width(); });
        std::stable_sort(big.begin(), big.end(),
                         [&](auto i, auto j) { return cases[i].notional > cases[j].notional; });
        Reduction a, b;
        size_t used = 0;
        const Qty w = before.right - before.left, z = after.right - after.left;
        const Qty n = Qty(cases.size());
        for (int pct : {0, 1, 5, 10, 25, 50, 100}) {
            size_t k = (cases.size() * pct + 99) / 100;
            while (used < k) {
                a.include(cases[wide[used]]);
                b.include(cases[big[used]]);
                ++used;
            }
            __int128 total = __int128(w) * (n - Qty(k)) + __int128(z) * k;
            Qty random = n ? Qty((total + n / 2) / n) : 0;
            out << symbol << ',' << pct << ",1," << before.marked << ',' << n << ',' << k << ','
                << before.notional << ',' << w << ',' << z << ',' << w - a.cap << ',' << random
                << ',' << a.width(before) << ',' << b.width(before) << ',' << a.lo(before) << ','
                << a.hi(before) << ',' << b.lo(before) << ',' << b.hi(before) << ','
                << a.cert(before) << ',' << b.cert(before) << ',' << a.wrong(before) << ','
                << b.wrong(before) << '\n';
        }
        require(w == a.cap && a.width(before) == z && b.width(before) == z, "budget mismatch");
    }
};
} // namespace withdraw
