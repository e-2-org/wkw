# Wikidata reconciliation

- **Matched:** 3218 of 3416 people
  - from their Wikipedia links: 1101
  - by search, high confidence (name and all known years agree): 381
  - by search, medium (one year agrees, or no years but the lifetime fits the people they knew and the English Wikipedia article has the same name): 1690
  - by search, low (no years to check; worth reviewing): 39
  - checked by hand: 7
- **Medium and low matches corroborated** by a Wikidata relationship or Wikipedia link to someone they knew: 1384 of 1729. The rest are only `skos:closeMatch` in the RDF.
- **Unmatched:** 198
- **Relationships Wikidata records between matched people:** 3482, of which 1668 are between people WKW already links

`wikidata-review.csv` lists every search match and unmatched person with its best candidates. To confirm or correct one, add it to `data/wikidata-overrides.csv` and re-run.

## Years that disagree with Wikidata (6)

Off by more than a year, or by more than two where WKW says *c.*

- Caspar Friedrich Wolff ([Q62837](https://www.wikidata.org/wiki/Q62837), high): birth 1733 here, 1734 on Wikidata
- Charles Piazzi Smyth ([Q1065789](https://www.wikidata.org/wiki/Q1065789), high): birth 1819 here, 1817 on Wikidata
- Jean-Baptiste Rousseau ([Q471026](https://www.wikidata.org/wiki/Q471026), high): birth 1671 here, 1670 on Wikidata
- John Flamsteed ([Q242388](https://www.wikidata.org/wiki/Q242388), high): death 1719 here, 1720 on Wikidata
- Richard Steele ([Q333148](https://www.wikidata.org/wiki/Q333148), high): birth 1672 here, 1671 on Wikidata
- William Thomson, Lord Kelvin ([Q122701](https://www.wikidata.org/wiki/Q122701), high): birth 1824 here, 1825 on Wikidata

## Two WKW people matched to the same item (0)

Either duplicates in WKW or a wrong match.


## People with Wikipedia links to more than one person (0)

The first was used. The others are usually relatives or collaborators.

