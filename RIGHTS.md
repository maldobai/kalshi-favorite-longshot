# Rights and release status

This working paper is a private draft for review by the author. External distribution and submission remain pending. The draft, the availability of code and the ability to reproduce an estimate do not certify permissions or imply endorsement by any provider.

Copyright © 2026 Mohammed Aldobai for original material to the extent applicable. No additional copyright license is granted here. Providers retain their respective rights.

## Main equity study

The study uses exchange sample files for the [Nasdaq Stock Market](https://emi.nasdaq.com/ITCH/Nasdaq%20ITCH/), [Nasdaq BX](https://emi.nasdaq.com/ITCH/Nasdaq%20BX%20ITCH/), the [March 2020 BX date](https://emi.nasdaq.com/ITCH/Nasdaq%20BX%20ITCH/March%2020/) and [Nasdaq PSX](https://emi.nasdaq.com/ITCH/Nasdaq%20PSX%20ITCH/). The research package includes code, digests and aggregate results. No original exchange files, extracted streams, executable order references, participant identifiers or per-order classifications are provided. The aggregate files still require a rights review. The older LOBSTER material is part of the research chronology and is unnecessary for the standalone equity replay.

Access to a sample file does not establish permission for a particular downstream use. Review the applicable source terms, including the [Nasdaq Data Artificial Intelligence Policy](https://www.nasdaqtrader.com/content/AdministrationSupport/AgreementsData/Data_AI_Policy.pdf) as applicable to the actual data and tools. Confirm research and retention rights, AI-assisted analysis, use of private hosting, disclosure of aggregates, confidential journal review, independent verification and any subsequent public release. Obtain any required authorization in writing.

The [replication guide](docs/equity-replay.md) explains how a permitted reader can check the aggregate calculations or obtain matching archives independently. The source digests identify the local versions. The author cannot grant access to a provider's data or promise future availability of a particular vintage. If reviewers cannot obtain approved inputs, the terms of any controlled verification arrangement must be settled with the provider and the journal.

## Historical research and separate event-market supplement

The [API Developer Agreement](https://assets.kalshi.com/Kalshi-Developer-Agreement.pdf), particularly sections 3.1 and 6.4, addresses data use, sharing and public statements. Rule 11.1 of the [exchange rulebook](https://assets.kalshi.com/regulatory/rulebook/Kalshi%20DCM%20Rulebook%20v.1.32.docx.pdf#page=77) addresses market data and derivative works. The [website data terms](https://kalshi-public-docs.s3.amazonaws.com/kalshi-data-terms-of-service.pdf) separately address website content.

The release contains aggregate research findings. It excludes the source histories and order-level observations. Confirm the necessary rights for research use and public disclosure in writing before distributing the paper, figures, tables or this research repository. A citation does not supply that permission.

The separate depth checks use the [archived sports repository](https://github.com/michael3vili/Kalshi-Sports-Market-Data/tree/aa0d311c2372e99db032e638d48e5a3b096aa64b), [KacData](https://kacdata.com/terms) and a [Kalshi Eye NFL sample](https://kalshieye.com/data/kalshi/kxnflgame/). These sources have separate terms. The repository includes aggregate analysis of those inputs. No raw extracts, tick-level book reconstructions, or trade records are bundled. Review each permitted use before public distribution.

The order-level benchmark uses the five [LOBSTER ten-level Nasdaq demonstration samples](https://php.lobsterdata.com/info/DataSamples.php). The independent Bitcoin day uses the [Kalshi Eye Bitcoin archive](https://kalshieye.com/data/kalshi/kxbtc15m/). Cite the underlying sources, review the applicable terms separately, and obtain any necessary research, replication and publication permissions. The companion package contains neither the demonstration ZIPs nor extracts of their message or order-book rows.
