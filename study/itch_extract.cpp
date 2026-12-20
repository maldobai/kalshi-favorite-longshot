// Bounded-memory reader for the length-prefixed Nasdaq BX and PSX TotalView-ITCH 5.0 samples.
// Build with a C++17 compiler and zlib. Output consists of private local intermediates.
#include <algorithm>
#include <array>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>
#include <zlib.h>

using i64 = std::int64_t;
using bytes = const unsigned char *;
constexpr i64 OPEN = 34200LL * 1000000000, CLOSE = 57600LL * 1000000000;

static void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}

static i64 read_be(bytes p, int n) {
    std::uint64_t v = 0;
    for (int i=0; i<n; ++i) v=(v<<8) | p[i];
    check(v <= INT64_MAX,"field outside signed storage");
    return static_cast<i64>(v);
}

static std::string stock(bytes p) {
    std::string s(reinterpret_cast<const char*>(p),8);
    while (!s.empty() && s.back()==' ') s.pop_back();
    return s;
}

struct Order { i64 key, size, born; };
using Ladder = std::map<i64,i64,std::greater<i64>>;

static std::array<i64,3> quote(const Ladder& book) {
    if (book.empty()) return {0,0,0};
    auto it=book.begin();
    i64 best=std::abs(it->first), size=it->second;
    if (book.size()<10) return {best,size,0};
    std::advance(it,9);
    return {best,size,std::abs(it->first)};
}

struct Book {
    std::string ticker;
    std::ofstream out;
    std::unordered_map<i64,Order> orders;
    Ladder bids,asks;  // asks use negative keys, so both ladders rank descending
    bool trading=false, operational=true, seeded=false, listed=false;
    i64 clock=0, reversals=0,rows=0,adds=0,retired=0,execs=0,exec_shares=0,
        cancels=0,deleted=0,replaced=0,diff_price=0,actions=0,hidden=0,crosses=0;
    void emit(i64 t,int kind,i64 ref,i64 qty,i64 key,i64 born,i64 level,bool atomic=false) {
        auto b=quote(bids), a=quote(asks);
        const std::array<i64,15> rec={t,kind,ref,qty,key,born,level,b[0],b[1],a[0],a[1],b[2],a[2],
                                      i64(trading && operational),i64(atomic)};
        out.write(reinterpret_cast<const char*>(rec.data()),sizeof(rec));
        ++rows;
    }
    void advance(i64 t) {
        if (t<clock) ++reversals;
        clock=std::max(clock,t);
        if (!seeded && clock>=OPEN) {
            emit(OPEN-1,0,0,0,0,0,0);
            seeded=true;
        }
    }
    bool live() const { return clock>=OPEN && clock<CLOSE; }
    void add(i64 ref,i64 key,i64 qty,bool atomic=false) {
        check(qty>0 && key!=0,"invalid add");
        check(orders.emplace(ref,Order{key,qty,clock}).second,"reused active ID");
        auto& n=(key>0?bids:asks)[key];
        n+=qty; ++adds;
        if (live()) emit(clock,1,ref,qty,key,clock,n,atomic);
    }
    Order remove(i64 ref,i64 size,int kind,bool atomic=false) {
        auto it=orders.find(ref);
        check(it!=orders.end(),"unknown order");
        Order o=it->second;
        if (kind==3) size=o.size;
        check(size>0 && size<=o.size,"invalid reduction");
        if (kind==4) {++execs; exec_shares+=size;}
        else if (kind==2) ++cancels;
        else ++deleted;
        auto& ladder=(o.key>0?bids:asks);
        auto z=ladder.find(o.key);
        check(z!=ladder.end() && z->second>=size,"inconsistent price level");
        const i64 level=z->second-=size;
        if (!level) ladder.erase(z);
        it->second.size-=size;
        if (!it->second.size) {orders.erase(it);++retired;}
        if (live()) emit(clock,kind,ref,size,o.key,o.born,level,atomic);
        return o;
    }
    void finalize() {
        check(listed && seeded && rows>1 && out.good(),"incomplete ticker stream");
        out.close();
        check(out.good() && adds-retired==i64(orders.size()),"inventory mismatch");
        Ladder b,a;
        for (auto const& kv: orders) {
            const Order& o=kv.second;
            (o.key>0?b:a)[o.key]+=o.size;
        }
        check(b==bids && a==asks,"closing book does not match active references");
    }
};

struct Decoder {
    std::array<Book,5> books;
    std::array<Book*,65536> lookup{};
    std::unordered_set<i64> matches;
    std::vector<i64> breaks;
    i64 count=0;
    bool opened=false,closed=false,finished=false;
    explicit Decoder(const std::string& path) {
        const std::uint16_t one=1;
        check(*reinterpret_cast<const unsigned char*>(&one)==1,"little-endian host required");
        int n=0;
        for (const char* name: {"AAPL","AMZN","GOOG","INTC","MSFT"}) {
            auto& b=books[n++]; b.ticker=name;
            b.out.open(path+"/"+name+".bin",std::ios::binary);
            check(b.out.good(),"cannot write private records");
        }
    }
    void handle(bytes p,int n) {
        check(n>=11 && !finished,"unexpected frame");
        ++count;
        const int locate=int(read_be(p+1,2));
        const char type=char(*p);
        if (type=='S') {
            check(n==12,"invalid system event");
            if (p[11]=='Q') opened=true;
            if (p[11]=='M') closed=true;
            if (p[11]=='C') finished=true;
            return;
        }
        if (type=='R') {
            check(n>=19 && locate>0,"invalid directory form");
            const auto sym=stock(p+11);
            for(auto& b:books) if(sym==b.ticker) {
                check(!b.listed && !lookup[locate],"duplicate directory assignment");
                lookup[locate]=&b; b.listed=true;
            }
            return;
        }
        if (type=='B') {
            check(n==19,"broken trade form"); breaks.push_back(read_be(p+11,8));return;
        }
        Book* ptr=lookup[locate];
        if (!ptr) return;
        auto& b=*ptr;
        b.advance(read_be(p+5,6));
        if (type=='H' || type=='h' || type=='Q') {
            check(n>=21,"trading action form");
            if (type=='H') {b.trading=(p[19]=='T'); ++b.actions;}
            if (type=='h') {b.operational=(p[20]=='T'); ++b.actions;}
            if (type=='Q') ++b.crosses;
            if (b.live()) b.emit(b.clock,type=='Q'?6:7,0,0,0,0,0);
            return;
        }
        if (type=='P') {++b.hidden;return;}
        if (type=='A'||type=='F') {
            check(n==(type=='A'?36:40) && stock(p+24)==b.ticker,"add order form");
            check(p[19]=='B'||p[19]=='S',"invalid side");
            b.add(read_be(p+11,8),(p[19]=='B'?1:-1)*read_be(p+32,4),read_be(p+20,4));
        } else if(type=='U') {
            check(n==35,"replace form");
            auto old=b.remove(read_be(p+11,8),0,3,true);
            b.add(read_be(p+19,8),(old.key>0?1:-1)*read_be(p+31,4),read_be(p+27,4),true);
            ++b.replaced;
        } else if (type=='E'||type=='C') {
            check(n==(type=='E'?31:36),"execution form");
            auto old=b.remove(read_be(p+11,8),read_be(p+19,4),4);
            matches.insert(read_be(p+23,8));
            if (type=='C' && read_be(p+32,4)!=std::abs(old.key)) ++b.diff_price;
        } else if (type=='X') {
            check(n==23,"cancellation form");
            b.remove(read_be(p+11,8),read_be(p+19,4),2);
        } else if (type=='D') {
            check(n==19,"deletion form");
            b.remove(read_be(p+11,8),0,3);
        } else {
            // Security-level administrative messages do not change displayed queues.
            check(std::string("YLFKJNI").find(type)!=std::string::npos,"unhandled message for selected stock");
        }
    }
    void done() {
        check(opened && closed && finished,"missing session markers");
        for (i64 id: breaks) check(!matches.count(id),"broken execution involves a selected order");
        std::cout<<"symbol,day_messages,day_breaks,rows,adds,execs,exec_shares,cancels,deleted,replaced,changed_execution_price,actions,hidden,crosses,clock_backsteps,closing_orders\n";
        for (auto &b:books) {
            b.finalize();
            std::cout<<b.ticker<<','<<count<<','<<breaks.size()<<','<<b.rows<<','<<b.adds<<','
                <<b.execs<<','<<b.exec_shares<<','<<b.cancels<<','<<b.deleted<<','<<b.replaced<<','
                <<b.diff_price<<','<<b.actions<<','<<b.hidden<<','<<b.crosses<<','<<b.reversals<<','<<b.orders.size()<<'\n';
        }
    }
};

int main(int argc,char** argv) {
    try {
        check(argc==3,"usage: itch_extract file.gz new-private-directory");
        Decoder decoder(argv[2]);
        gzFile f=gzopen(argv[1],"rb");
        check(f!=nullptr,"open ITCH stream");
        gzbuffer(f,1<<20);
        std::vector<unsigned char> buf(4<<20);
        size_t have=0;
        while(true) {
            const int n=gzread(f,buf.data()+have,static_cast<unsigned>(buf.size()-have));
            check(n>=0,"gzip read error");
            if(!n) break;
            have+=n;
            size_t pos=0;
            while(have-pos>=2) {
                const size_t len=read_be(buf.data()+pos,2);
                check(len>=11 && len<=512,"frame size");
                if(have-pos<len+2) break;
                decoder.handle(buf.data()+pos+2,int(len));
                pos+=len+2;
            }
            have-=pos;
            std::move(buf.begin()+pos,buf.begin()+pos+have,buf.begin());
        }
        check(gzclose(f)==Z_OK && !have,"incomplete file");
        decoder.done();
        return 0;
    } catch(const std::exception& e) {
        std::cerr<<e.what()<<'\n'; return 1;
    }
}
