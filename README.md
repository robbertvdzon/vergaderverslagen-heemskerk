# Raadsmap voor Heemskerk

**Installeren** — Open `Raadsmap.dmg`, sleep de app naar Programma’s en start Raadsmap.
Hetzelfde bestand bevat een Intel-uitvoering (macOS 13.4+) en een Apple Silicon-uitvoering
(macOS 14+). Houd minstens 5 GB vrij. De app is lokaal ondertekend, zonder Apple
Developer ID of notarisatie. macOS kan de eerste start blokkeren.
Zie [Apps veilig openen](https://support.apple.com/nl-nl/102445).

**Aanmelden** — Open Instellingen met het schuifjesicoon rechtsboven. Kies ‘Inloggen met ChatGPT’ en volg de stappen in de browser.
De meegeleverde Codex CLI gebruikt de eigen ChatGPT-aanmelding met Codex-toegang.
Een bestaande Codex-aanmelding wordt herkend. Een API-sleutel is niet nodig.
Een ChatGPT-desktopsessie alleen is geen garantie dat Codex al is aangemeld.
De gebruikslimieten van de gebruiker gelden.

## Automatische modelkeuze

Na aanmelding vraagt de Mac-app bij elke start de zichtbare tekstmodellen op via
Codex `model/list`. Bij meerdere opties vraagt hij het standaardmodel één keer om
een geschikt, bij voorkeur licht model aan te bevelen. Dit kost een korte aanvraag
van je Codex-tegoed. De vraag bevat alleen de modelbeschrijvingen en de taak,
zonder vergaderstukken. De app controleert of de keuze op de lijst staat.
Bij problemen met de keuze gebruikt hij het standaardmodel. Klik in Instellingen op
‘Tekstmodel’ voor de lijst, de keuze en de reden. Het advies is geen kwaliteitstest.

De keuze geldt voor de werknotities, samenvattingen en verslagen tijdens deze
sessie. Whisper Small blijft lokaal de audio uitschrijven. De losse opdrachtregelversie
gebruikt de standaardinstelling van Codex.

## Gebruik

Raadsmap opent op de huidige maand. Blader met de pijlen naast het jaartal door de
maanden of kies ‘Deze maand’ om terug te keren. De kalender toont openbare
vergaderingen van Heemskerk tot en met vandaag. Een vinkje markeert dagen met
verwerkte vergaderingen. De app leidt het vergadertype af uit de titel van de gemeente.
Klik op een vergaderdag en kies zo nodig het tijdstip.
‘Bron’ opent de agenda. ‘Laatst verwerkt’ springt naar de recentst verwerkte
vergadering. Via het schuifjesicoon bereik je ChatGPT, automatisch verwerken
en de archiefmap.

- **Geen opname** betekent dat de bron nog geen openbare opname vermeldt.
- **Verwerken** downloadt de opname en maakt de documenten. Laat de app open.
- De voortgang onderaan blijft zichtbaar bij het bladeren. Tijdens het ophalen en
  transcriberen zie je hoeveel opnametijd is verwerkt. Het percentage geldt voor
  de betreffende stap. Bij ChatGPT zie je de taak en de verstreken tijd.
- **Stoppen** onderbreekt alleen de actieve vergadering. Afgeronde documenten
  blijven bewaard. Automatische verwerking slaat die vergadering over totdat je
  **Hervatten** kiest. Een niet-afgeronde transcriptie begint opnieuw bij het begin.
- **Deels verwerkt** betekent dat er al pdf’s zijn. Met ‘Aanvullen’ gebruikt de app
  een eerder transcript opnieuw en herstelt hij ontbrekende documenten.
- **Verwerkt** betekent dat alle drie de pdf’s op deze Mac staan. Klik op een titel
  om een pdf te lezen of op ‘Open map’ voor de pdf’s van die vergadering.
- **Nieuwe opnamen automatisch verwerken** is optioneel. Bij inschakelen worden ook
  bestaande opnamen van de laatste twee weken verwerkt. Zolang de app open is,
  controleert hij de agenda elk kwartier. Verder terugbladeren start geen oudere
  verwerkingen. Uitschakelen laat een lopende verwerking afmaken.

De bestanden staan onder `~/Gemeentevergaderingen/<vergadernummer>/`. Op een
andere Mac begint dit archief leeg. De app verstuurt het archief en de login niet
mee met de installatie. De pdf’s zijn automatisch opgesteld en kunnen herkenningsfouten
bevatten. Controleer belangrijke namen, cijfers en stemmingen in de opname.

| Bestand | Inhoud |
| --- | --- |
| `*-samenvatting.pdf` | Belangrijkste uitkomsten voor inwoners |
| `*-verslag-PRO.pdf` | Argumenten per fractie, reacties, stemmingen en toezeggingen. Een aparte afsluiting voor herkenbare bijdragen van PRO. |
| `*-transcript.pdf` | Volledige automatische transcriptie met tijdcodes per opname |

De app plaatst alleen de drie pdf’s in de vergadermap. Bewerkbare bronbestanden
staan apart in `~/Library/Application Support/Raadsmap/Werkbestanden/<vergadernummer>/`.
Bij de eerste start verhuist Raadsmap bestaande bronbestanden en het oude algemene
verslag naar deze locatie. Het bestaande PRO-verslag blijft behouden.
Bij nieuwe vergaderingen komen citaten uit het automatische transcript.
Controleer de woorden en de spreker aan de hand van de opname.

## Gegevens en software

FFmpeg en Whisper small draaien lokaal. De tijdelijke audio kost ongeveer 115 MB
per uur en wordt na verwerking verwijderd. ChatGPT ontvangt de transcripttekst
voor de samenvatting en het verslag. Lange transcripties worden in delen verwerkt.
De openbare kalender en de opnamen komen van NotuBiz. Er is geen achtergrondservice,
OpenShift-installatie of Telegram-koppeling.

De app start de verwerking in een afzonderlijk proces. Daardoor blijft de
kalender beschikbaar als de spraakherkenning uitvalt. Stoppen beëindigt ook
de bijbehorende download of Codex-opdracht.

## Ontwikkeling

Gebruik Python 3.12 en `uv pip install -r requirements.txt` in een lokale omgeving.
De bronversie vereist ook FFmpeg en de Codex CLI in PATH. Start `python gui.py`
of gebruik `./Start.command` voor de opdrachtregel. Beide kopiëren bekende oude
resultaten uit `transcripties/` zonder bestanden te overschrijven.

```sh
./Start.command                         # controle vanaf 24 december 2026
./Start.command --volgen                # elk kwartier tot Ctrl+C
./Start.command --vanaf 2026-12-01
./Start.command --vergadering 1444348
.venv/bin/python -m unittest -v
```

Bouw op een Apple Silicon-Mac met Rosetta, Xcode Command Line Tools en uv via
`packaging/release.sh`. Dit maakt `dist/Raadsmap.dmg`. De zelftest gebruikt
de eerste 25 seconden van een openbare opname en geen ChatGPT-tegoed.
De distributie bevat alleen de geselecteerde applicatieonderdelen, modelbestanden,
licenties en een korte installatiehandleiding. De ontwikkelomgeving en lokale
resultaten vallen buiten de schijfkopie.
