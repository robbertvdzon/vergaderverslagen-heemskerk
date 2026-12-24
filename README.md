# Gemeentevergaderingen van Heemskerk

Dubbelklik op **Start.command** op je Mac. De tool controleert de openbare
NotuBiz-kalender vanaf 24 december 2026, verwerkt nieuwe opnamen en sluit af.
Open daarna de map **transcripties**. De tool maakt per vergadering drie bestanden.

| Bestand | Inhoud |
| --- | --- |
| `<nummer>-samenvatting.md` | Kort overzicht van de belangrijkste uitkomsten, gericht op één pagina |
| `<nummer>-verslag.md` | Uitgebreid verslag met argumenten per partij, reacties van het college, stemmingen en toezeggingen. Bij lange vergaderingen is het doel 5 tot 10 pagina’s. |
| `<nummer>-transcript.txt` | Volledige automatische transcriptie met tijdcodes per opname |

## Gebruik in Terminal

Ga naar de projectmap en kies één van deze opdrachten.

```sh
cd ~/git/gemeente-transcriptie
./Start.command                         # Eén controle
./Start.command --volgen                # Elk kwartier tot Ctrl+C
./Start.command --vanaf 2026-12-01      # Ook eerdere vergaderingen
./Start.command --vergadering 1444348    # Hele Begrotingsraad van 10 november 2026
```

[Motie M5.6](https://heemskerk.raadsinformatie.nl/vergadering/1444348#ai_10746642)
heeft geen eigen begin- of eindtijd in de bron. De tool verwerkt de hele vergadering.
De [commissie van 21 januari 2027](https://heemskerk.raadsinformatie.nl/vergadering/1575480)
valt binnen de standaardperiode zodra de opname beschikbaar is.

## Wat gebeurt er met de gegevens?

- De tool haalt openbare opnamen op met ffmpeg. Voor een lange vergadering is
  veel downloadverkeer en tijdelijk circa 115 MB schijfruimte per uur audio nodig.
- Faster Whisper small zet de audio lokaal om naar Nederlands. Het model
  wordt bij eerste gebruik gedownload. De tijdelijke audio wordt na verwerking verwijderd.
- De tool geeft de transcripttekst via `codex exec` aan OpenAI met je bestaande
  ChatGPT-login. Voor lange transcripties maakt de tool eerst gedetailleerde
  notities per deel. Die vormen de gedeelde bron voor beide versies. Dit verbruikt
  je Codex-gebruikslimiet. Er is geen aparte API-sleutel nodig.
- Controleer namen, bedragen en stemmingen aan de hand van de opname.
  Alle drie de bestanden zijn automatisch opgesteld en kunnen fouten bevatten.
- Afgeronde vergaderingen worden overgeslagen. Bij een bestaand transcript
  vult de tool alleen ontbrekende of lege versies aan. Een eerder gemaakte korte
  samenvatting blijft dus intact als je het uitgebreide verslag toevoegt. Gebruik voor oudere
  vergaderingen opnieuw dezelfde optie. De map transcripties blijft buiten Git.
- De tool start geen server en installeert geen achtergrondtaak. Tijdens slaapstand
  pauzeert de verwerking. Bij de volgende start kijkt de tool opnieuw terug.

## Benodigdheden

macOS met ffmpeg, uv en de Codex CLI. Meld je met `codex login` aan via ChatGPT.
De starter maakt zo nodig een lokale Python 3.12-omgeving met faster-whisper.
Voer de tests uit met `.venv/bin/python -m unittest -v`.
