// Lossless subsetting of a length-prefixed TotalView ITCH gzip stream.
// Preserve each selected frame verbatim, including its length and file order.
// Stream-wide system events and all trade breaks survive the stock filter.
#include <array>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>
#include <unistd.h>
#include <unordered_set>
#include <vector>
#include <zlib.h>

static unsigned u16(const unsigned char *p) {
    return (unsigned(p[0]) << 8) + p[1];
}
static void require(bool b, const char *why) {
    if (!b)
        throw std::runtime_error(why);
}
int main(int argc, char **argv) {
    try {
        require(argc >= 4, "usage: filter source.gz|- target.gz symbol ...");
        std::unordered_set<std::string> wanted(argv + 3, argv + argc);
        std::array<bool, 65536> active{};
        std::uint64_t frames = 0, kept = 0, bytes = 0;
        unsigned opens = 0, closes = 0, ends = 0;
        const auto input =
            std::string(argv[1]) == "-" ? gzdopen(dup(STDIN_FILENO), "rb") : gzopen(argv[1], "rb");
        require(input, "cannot open input");
        auto output = gzopen(argv[2], "wb5");
        require(output, "cannot open output");
        gzbuffer(input, 1 << 20);
        gzbuffer(output, 1 << 20);
        std::vector<unsigned char> block(4 << 20);
        std::size_t have = 0;
        for (;;) {
            int m = gzread(input, block.data() + have, static_cast<unsigned>(block.size() - have));
            require(m >= 0, "decompression or integrity error");
            if (!m)
                break;
            have += m;
            std::size_t pos = 0;
            while (have >= pos + 2) {
                auto start = block.data() + pos;
                unsigned n = u16(start);
                require(n >= 11 && n <= 512, "unexpected frame length");
                if (pos + n + 2 > have)
                    break;
                const unsigned char *p = start + 2;
                const char type = static_cast<char>(p[0]);
                const unsigned loc = u16(p + 1);
                if (type == 'R') {
                    require(n >= 19 && loc, "bad directory entry");
                    std::string symbol(reinterpret_cast<const char *>(p + 11), 8);
                    while (!symbol.empty() && symbol.back() == ' ')
                        symbol.pop_back();
                    active[loc] = wanted.count(symbol) != 0;
                }
                if (type == 'S') {
                    require(n == 12, "bad system event");
                    opens += (p[11] == 'Q');
                    closes += (p[11] == 'M');
                    ends += (p[11] == 'C');
                }
                if (active[loc] || type == 'S' || type == 'B') {
                    require(gzwrite(output, start, n + 2) == int(n + 2), "cannot store frame");
                    ++kept;
                    bytes += n + 2;
                }
                ++frames;
                pos += n + 2;
            }
            have -= pos;
            std::memmove(block.data(), block.data() + pos, have);
        }
        require(gzclose(input) == Z_OK && have == 0, "truncated source");
        require(gzclose(output) == Z_OK, "cannot finish output");
        require(frames >= kept && kept > 0, "empty source");
        std::cout << frames << ',' << kept << ',' << bytes << ',' << opens << ',' << closes << ','
                  << ends << '\n';
        return 0;
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
