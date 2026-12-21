// Replay already accessible local archives. No per-order outputs or network calls.
#include "withdrawal_book.hpp"
#include <charconv>
#include <cstring>
#include <memory>
#include <string_view>
#include <zlib.h>
using namespace withdraw;
namespace {
using namespace std;
using Byte = unsigned char;
using Ptr = const Byte *;
Id field(Ptr p, int n) {
    Id x = 0;
    for (int j = 0; j < n; j++)
        x = (x << 8) | p[j];
    return x;
}
string name_at(Ptr p) {
    string s((const char *)p, 8);
    while (!s.empty() && s.back() == ' ')
        s.pop_back();
    return s;
}
struct Archive {
    map<string, unique_ptr<Book>> issues;
    array<Book *, 65536> codes{};
    unordered_map<Id, Book *> executions;
    set<Id> breaks;
    map<string, Qty> symbol_seq;
    set<string> seen_open, seen_close;
    Qty end, frames = 0, source_seq = 0;
    bool itch;
    int so = 0, sq = 0, sm = 0, sc = 0;
    Archive(Qty cutoff, bool form, int count, char **names) : end(cutoff), itch(form) {
        for (int j = 0; j < count; j++) {
            auto &b = issues[names[j]];
            require(!b, "duplicate symbol");
            b = make_unique<Book>();
            b->name = names[j];
            b->stop = end;
            b->numeric = itch;
        }
    }
    void message(Ptr p, int len) {
        char k = p[0];
        ++frames;
        int loc = int(field(p + 1, 2));
        if (k == 'S') {
            require(len == 12, "system event");
            so += p[11] == 'O';
            sq += p[11] == 'Q';
            sm += p[11] == 'M';
            sc += p[11] == 'C';
            return;
        }
        if (k == 'B') {
            require(len == 19, "break");
            breaks.insert(field(p + 11, 8));
            return;
        }
        if (k == 'R') {
            require(len >= 25 && loc, "directory");
            auto it = issues.find(name_at(p + 11));
            if (it != issues.end()) {
                auto &b = *it->second;
                require(!codes[loc] && !b.listed, "duplicate directory");
                b.listed = true;
                b.listing = p[19];
                b.round_lot = Qty(field(p + 21, 4));
                codes[loc] = &b;
            }
            return;
        }
        auto ptr = codes[loc];
        if (!ptr)
            return;
        auto &b = *ptr;
        b.advance(Qty(field(p + 5, 6)));
        if (k == 'H' || k == 'h' || k == 'Q') {
            require(len >= 21, "status");
            b.interrupt();
            if (k == 'H')
                b.live = p[19] == 'T';
            if (k == 'h')
                b.operational = p[20] == 'T';
            if (k == 'Q') {
                require(len == 40, "auction");
                if (p[39] == 'O')
                    b.opening = b.clock;
            }
        } else if (k == 'A' || k == 'F') {
            require(len == (k == 'A' ? 36 : 40) && name_at(p + 24) == b.name &&
                        (p[19] == 'B' || p[19] == 'S'),
                    "add");
            b.add(field(p + 11, 8), p[19] == 'S', field(p + 32, 4), field(p + 20, 4));
        } else if (k == 'U') {
            require(len == 35, "replace");
            b.replace(field(p + 11, 8), field(p + 19, 8), field(p + 31, 4), field(p + 27, 4));
        } else if (k == 'D' || k == 'X') {
            require(len == (k == 'D' ? 19 : 23), "decrease");
            b.reduce(field(p + 11, 8), k == 'D' ? 0 : field(p + 19, 4),
                     k == 'D' ? Action::Retire : Action::Cancel);
        } else if (k == 'E' || k == 'C') {
            require(len == (k == 'C' ? 36 : 31), "execution");
            b.reduce(field(p + 11, 8), field(p + 19, 4), Action::Ordinary,
                     k == 'C' ? field(p + 32, 4) : 0, k == 'E' || p[31] == 'Y');
            auto a = executions.emplace(field(p + 23, 8), &b);
            require(a.second || a.first->second == &b, "match spans stocks");
        } else
            require(string("PLYNKIJVW").find(k) != string::npos, "unknown event type");
    }
    // Whole-file consistency is required. A partial archive must not create
    // artificial zeroes for an absent stock.
    void read_itch(gzFile h) {
        vector<Byte> buf((4 << 20) + 512);
        size_t pos = 0;
        while (true) {
            auto n = gzread(h, buf.data() + pos, 4 << 20);
            require(n >= 0, "itch stream read");
            if (n == 0)
                break;
            size_t used = 0;
            pos += n;
            while (pos >= used + 2) {
                int length = int(field(buf.data() + used, 2));
                require(length >= 11 && length < 511 && !sc, "malformed ITCH");
                if (used + length + 2 > pos)
                    break;
                message(buf.data() + used + 2, length);
                used += 2 + length;
            }
            pos -= used;
            memmove(buf.data(), buf.data() + used, pos);
        }
        require(!pos && so == 1 && sq == 1 && sm == 1 && sc == 1, "missing system markers");
        for (auto id : breaks)
            if (executions.count(id))
                executions.at(id)->error = "trade_break";
    }
    static Id value(string_view s) {
        Id x = 0;
        auto [p, e] = from_chars(s.data(), s.data() + s.size(), x);
        require(e == errc() && p == s.data() + s.size(), "noninteger");
        return x;
    }
    static Qty ticks(string_view s) {
        auto p = s.find('.');
        Qty q = 0;
        if (p != 0)
            q = Qty(value(s.substr(0, p))) * 10000;
        if (p != string_view::npos) {
            auto tail = s.substr(p + 1);
            Qty mult = 1000;
            for (char c : tail) {
                require(c >= '0' && c <= '9' && (mult || c == '0'), "price_scale");
                q += mult * (c - '0');
                mult /= 10;
            }
        }
        require(q > 0, "zero_price");
        return q;
    }
    static Qty stamp(string_view s) {
        require(s.size() >= 8 && s[2] == ':' && s[5] == ':', "bad_time");
        Qty t = Qty(value(s.substr(0, 2)) * 3600 + value(s.substr(3, 2)) * 60 +
                    value(s.substr(6, 2))) *
                second;
        if (s.size() > 8) {
            require(s[8] == '.' && s.size() <= 18, "fractional_time");
            auto tail = s.substr(9);
            if (tail.empty())
                return t;
            Qty n = Qty(value(tail));
            for (size_t i = tail.size(); i < 9; i++)
                n *= 10;
            t += n;
        }
        return t;
    }
    void record(string_view row) {
        ++frames;
        while (row.size() && (row.back() == '\n' || row.back() == '\r'))
            row.remove_suffix(1);
        array<string_view, 64> f{};
        size_t n = 0;
        while (true) {
            auto at = row.find(',');
            require(n < f.size(), "field overflow");
            f[n++] = row.substr(0, at);
            if (at == string_view::npos)
                break;
            row.remove_prefix(at + 1);
        }
        require(n >= 5, "short TAQ record");
        int k = int(value(f[0]));
        auto seq = Qty(value(f[1]));
        require(seq > source_seq, "channel sequence not increasing");
        source_seq = seq;
        // Older and current layouts differ in the imbalance / refresh columns.
        size_t col = k == 3 ? 2 : 3;
        if ((k == 105 || k == 106) && !issues.count(string(f[3])) && issues.count(string(f[4])))
            col = 4;
        string name(f[col]);
        if (!issues.count(name))
            return;
        auto &b = *issues.at(name);
        if (k == 3) {
            require(!b.listed && n >= 8 && !f[5].empty(), "ambiguous mapping");
            b.listed = true;
            b.listing = f[5][0];
            b.round_lot = Qty(value(f[7]));
            return;
        }
        if (!b.error.empty())
            return;
        try {
            require(b.listed, "missing_mapping");
            auto symbol_n = Qty(value(f[col + 1]));
            Qty &last = symbol_seq[name];
            if (symbol_n != last + 1) {
                ++b.gaps;
                b.error = "sequence_gap";
                return;
            }
            last = symbol_n;
            b.advance(stamp(f[2]));
            if (k == 34) {
                require(n >= 14, "status_layout");
                bool was = b.trading();
                b.live = f[13] == "O";
                if (f[5] == "4" || f[5] == "6")
                    b.operational = false;
                if (f[5] == "5")
                    b.operational = true;
                if (f[5] == "O")
                    b.operational = f[6] == "~" || f[6].empty();
                if (was != b.trading())
                    b.interrupt();
            } else if (k == 100) {
                require(n >= 9 && (f[8] == "B" || f[8] == "S"), "add_layout");
                b.add(value(f[5]), f[8] == "S", ticks(f[6]), value(f[7]));
            } else if (k == 101) {
                require(n >= 10, "modify_layout");
                ++b.modifies;
                auto id = value(f[5]);
                auto old = b.orders.at(id);
                auto price = ticks(f[6]);
                auto qty = Qty(value(f[7]));
                require((f[9] == "B" || f[9] == "S") && old.side == (f[9] == "S"), "modify_side");
                require(f[8] == "0" || f[8] == "1" || f[8].empty(), "priority_code");
                if (!qty) {
                    ++b.zero;
                    b.reduce(id, 0, Action::Retire);
                } else if (old.price != price || qty > old.remaining || f[8] == "1")
                    b.replace(id, id, price, qty);
                else if (qty < old.remaining)
                    b.reduce(id, old.remaining - qty, Action::Cancel);
            } else if (k == 102) {
                require(n >= 6, "delete_layout");
                b.reduce(value(f[5]), 0, Action::Retire);
            } else if (k == 103) {
                require(n >= 13, "trade_layout");
                if (f[12] == "O" || f[12] == "5" || f[12] == "6")
                    b.interrupt();
                if (f[12] == "O")
                    b.opening = b.clock;
                bool prior = b.live;
                if (f[12] == "O" || f[12] == "5" || f[12] == "6")
                    b.live = false;
                b.reduce(value(f[5]), value(f[8]), Action::Ordinary, ticks(f[7]), f[9] == "1");
                b.live = prior;
            } else if (k == 104) {
                require(n >= 10, "replace_layout");
                auto old = value(f[5]);
                require((f[9] == "B" || f[9] == "S") && b.orders.at(old).side == (f[9] == "S"),
                        "replace_side");
                b.replace(old, value(f[6]), ticks(f[7]), value(f[8]));
            } else if (k == 111)
                b.interrupt();
            else if (k == 112)
                b.error = "trade_break";
            else if (k == 106)
                b.error = "refresh";
            else if (k != 105 && k != 110 && k != 113 && k != 114)
                b.error = "unknown_record";
        } catch (const out_of_range &) {
            b.error = "unresolved_reference";
        } catch (const runtime_error &e) {
            // Only explicit data quality failures can quarantine a stock.
            auto what = string(e.what());
            if (what == "absent_id" || what == "bad_size" || what == "duplicate_id" ||
                what == "zero_price")
                b.error = what;
            else
                throw;
        }
    }
    void read_taq(gzFile f) {
        source_seq = 0;
        array<char, 8192> b{};
        while (gzgets(f, b.data(), int(b.size()))) {
            auto n = strlen(b.data());
            require(n < b.size() - 1, "oversized message");
            record({b.data(), n});
        }
    }
    void read(const char *path) {
        auto f = gzopen(path, "rb");
        require(f, "file missing");
        gzbuffer(f, 1 << 20);
        if (itch)
            read_itch(f);
        else
            read_taq(f);
        require(gzeof(f) && gzclose(f) == Z_OK, "archive verification");
    }
    void finish(Output &f) {
        for (auto &[s, ptr] : issues) {
            auto &b = *ptr;
            if (b.error.empty())
                b.finish();
            b.emit(f);
        }
        cout << frames << ',' << breaks.size() << '\n';
    }
};
} // namespace
int main(int argc, char **argv) {
    try {
        Qty duration = 60;
        if (argc > 3 && string(argv[1]) == "--horizon-seconds") {
            duration = stoll(argv[2]);
            require(duration > 0 && duration <= 300, "invalid horizon");
            argc -= 2;
            argv += 2;
        }

        require(argc >= 7, "replay itch|taq output-dir end-sec file-count inputs... tickers...");
        bool itch = string(argv[1]) == "itch";
        require(itch || string(argv[1]) == "taq", "unknown format");
        auto n = stoi(argv[4]);
        auto cutoff = stoll(argv[3]);
        require(n >= 1 && argc > 5 + n && (!itch || n == 1) && cutoff > 34500 && cutoff < 86400,
                "arguments");
        Output out(argv[2]);
        Archive files(cutoff * second, itch, argc - 5 - n, argv + 5 + n);
        for (auto &item : files.issues)
            item.second->horizon = duration * second;
        for (int j = 0; j < n; j++)
            files.read(argv[5 + j]);
        files.finish(out);
        out.close();
    } catch (const exception &ex) {
        cerr << ex.what() << '\n';
        return 1;
    }
}
