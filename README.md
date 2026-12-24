# Transcriptie van gemeentevergaderingen

Doel is om van een audio- of video-opname van een gemeentelijke vergadering een doorzoekbaar Nederlands transcript te maken.

## Voorstel voor een eerste versie

1. Lees een lokaal audio- of videobestand in.
2. Zet de spraak om naar tekst met een begintijd per fragment.
3. Exporteer het transcript als tekstbestand zodat een lezer elk fragment in de opname kan terugvinden.

De repository bevat nog geen werkende transcriptiesoftware. De keuze voor een spraakherkenningsmodel staat open.

## Lokale bestanden

Bewaar opnamen in `opnamen/` en gegenereerde transcripties in `transcripties/`. Git negeert beide mappen.
