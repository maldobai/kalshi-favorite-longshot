// Select a fixed roster from a local, comma-delimited TAQ Integrated channel.
// Data rows are retained verbatim, in original file order.
#include <array>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_set>
#include <unistd.h>
#include <zlib.h>

static void check(bool value, const char *msg) {
    if (!value)
        throw std::runtime_error(msg);
}
int main(int argc, char **argv) {
    try {
        check(argc >= 4, "usage: filter source.gz|- target.gz symbols...");
        std::unordered_set<std::string_view> wanted(argv + 3, argv + argc);
        auto in = std::string(argv[1]) == "-" ? gzdopen(dup(STDIN_FILENO), "rb")
                                              : gzopen(argv[1], "rb");
        check(in, "source missing");
        auto out = gzopen(argv[2], "wb5");
        check(out, "cannot create output");
        gzbuffer(in, 1 << 20);
        gzbuffer(out, 1 << 20);
        std::array<char, 8192> buffer{};
        std::uint64_t all = 0, kept = 0, total = 0;
        while (gzgets(in, buffer.data(), int(buffer.size()))) {
            auto n = std::strlen(buffer.data());
            check(n > 0 && n < buffer.size() - 1, "invalid or oversized TAQ message");
            std::string_view row(buffer.data(), n);
            ++all;
            bool select = false;
            for (int i = 0; i < 5; i++) {
                auto comma = row.find(',');
                auto field = row.substr(0, comma);
                if ((i == 2 && buffer[0] == '3' && buffer[1] == ',') || i == 3 || i == 4) {
                    if (wanted.count(field)) {
                        select = true;
                        break;
                    }
                }
                if (comma == std::string_view::npos)
                    break;
                row.remove_prefix(comma + 1);
            }
            if (select) {
                check(gzwrite(out, buffer.data(), unsigned(n)) == int(n), "write failed");
                ++kept;
                total += n;
            }
        }
        check(gzeof(in) && gzclose(in) == Z_OK, "incomplete TAQ stream");
        check(gzclose(out) == Z_OK && all > 0 && all >= kept, "bad selection");
        std::cout << all << ',' << kept << ',' << total << '\n';
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
