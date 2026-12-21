# Top-of-book check

I added this source check after processing the July National sessions and July 1 NYSE integrated feed. It is diagnostic and changes no order selection, valuation convention, aggregation or hypothesis. The [quote files](../design/quote_channels.csv) cover the same dates and venues. They enter only this check. The [NYSE BBO](https://ftp.nyse.com/Historical%20Data%20Samples/TAQ%20NYSE%20BBO/) and [National BBO](https://ftp.nyse.com/Historical%20Data%20Samples/TAQ%20NYSE%20NATIONAL%20BBO/) inventories retain 14 and six quote channels per day respectively.

A retained order balance at the end of an exchange file is not sufficient by itself to establish the accuracy of the replay during the sample. Compare the reconstructed local prices with the exchange's separately published best bid and offer (BBO). The [TAQ Products Client Specification, version 2.4a](https://www.nyse.com/publicdocs/nyse/data/TAQ_XDP_Products_Client_Spec_v2.4a.pdf) describes quote message 140 and round-lot volumes. A displayed inside price can be established by an odd lot. It need not be an exchange-quoted round-lot price.

For every mapped instrument in the fixed July design, sample the last state strictly before each minute from 09:35 to 15:54 Eastern inclusive. Retain no-quote cases separately. Compare bid and ask separately, counting a missing side as zero. Report matches including zeroes and conditional on a positive quote in either series. Keep three definitions for the reconstructed price.

1. Use any displayed size, the measurement in the paper.
2. Use the best single price whose displayed size is at least the round-lot threshold in the symbol mapping.
3. Walk the displayed side from the best price until reaching that threshold across prices.

All three comparisons are descriptive. They make different choices about small orders. I use no estimated corrections, change no trading-day admission rule, and do not substitute the separate quotes for the local midpoint. An unresolved discrepancy requires caution when interpreting the July evidence. No comparison of prices can verify individual recipients or detect all possible errors between sampled minutes.

## Secondary midpoint sensitivity

After seeing the first two quote channels I added a paired valuation sensitivity, applied to every original order panel. I value the same eligible orders once at the any-size midpoint and once at the midpoint defined by cumulative depth reaching one round lot on each side. The lot threshold comes from that day’s symbol mapping or ITCH stock directory. Both quotes must exist. The separate BBO files do not enter this alternative valuation, which uses only local depth. This sensitivity is exploratory and never replaces the original primary result.
