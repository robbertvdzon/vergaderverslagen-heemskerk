# Vergaderverslagen Heemskerk

[Download het installatiepakket voor macOS (.pkg)](https://github.com/robbertvdzon/vergaderverslagen-heemskerk/releases/latest/download/Vergaderverslagen-Heemskerk.pkg)

## Installeren op de Mac

1. Sluit een eventueel geopende versie. Je bestaande pdf’s blijven beschikbaar.
2. Dubbelklik op `Vergaderverslagen-Heemskerk.pkg`. Kies **Ga door** en **Installeer**.
   macOS kan om een beheerderswachtwoord vragen.
3. Open **Vergaderverslagen Heemskerk** vanuit **Programma’s**. De app maakt de mappen zelf aan.

Het pakket is niet ondertekend met een Apple Developer ID en is niet door Apple genotariseerd.
Kan Apple het pakket of de app niet verifiëren? Controleer of de download afkomstig is van
[onze GitHub-release](https://github.com/robbertvdzon/vergaderverslagen-heemskerk/releases/latest).
Vertrouw je het bestand en is het ongewijzigd, ga dan na de melding naar **Systeeminstellingen → Privacy en beveiliging**.
Kies bij het betreffende bestand **Open toch** en bevestig. Volg bij een melding over gedetecteerde
malware of een beschadigd bestand [het advies van Apple](https://support.apple.com/nl-nl/102445).

De app werkt op Intel vanaf macOS 13.4 en op Apple Silicon vanaf macOS 14.
Houd minstens 5 GB vrij. Wil je de app zelf naar een map kopiëren, kies dan
[de schijfkopie (.dmg)](https://github.com/robbertvdzon/vergaderverslagen-heemskerk/releases/latest/download/Vergaderverslagen-Heemskerk.dmg).
Je hebt maar één van de twee downloads nodig.

**Aanmelden** — Open Instellingen met het schuifjesicoon rechtsonder. Kies ‘Inloggen met ChatGPT’ en volg de stappen in de browser.
De meegeleverde Codex CLI gebruikt de eigen ChatGPT-aanmelding met Codex-toegang.
Een bestaande Codex-aanmelding wordt herkend. Een API-sleutel is niet nodig.
Een ChatGPT-desktopsessie alleen is geen garantie dat Codex al is aangemeld.
De gebruikslimieten van de gebruiker gelden.

## Bijwerken

Vanaf 1.9.0 controleert de app bij het starten op GitHub of er een nieuwere
openbare versie met installatiepakket is. Hiervoor is geen GitHub-account nodig.
Je kunt ook via **Instellingen → Zoek naar updates** controleren.
Klik bij een nieuwe versie op **Download en sluit app**. Open het gedownloade
.pkg-bestand in Downloads en start de app na installatie opnieuw vanuit Programma’s.
Er wordt niets geïnstalleerd zonder jouw toestemming. Rond lopende taken eerst af.
Bij problemen met GitHub kun je de app gewoon blijven gebruiken.

## Transcriptie kiezen

Standaard werkt Whisper Small op de Mac. Dit kost geen OpenRouter-tegoed.
Voor snellere transcriptie kun je bij **Instellingen → OpenRouter koppelen**
een eigen [OpenRouter-account](https://openrouter.ai/) met tegoed koppelen.
Geef toestemming in je browser. De aanmelding kan een adres met
`localhost` tonen. De sleutel wordt op deze Mac in de sleutelhanger bewaard.
Deel de sleutel niet. Ontkoppelen verwijdert de lokale koppeling. Je kunt
de sleutel ook [bij OpenRouter intrekken](https://openrouter.ai/settings/keys).

De app haalt eerst de openbare opname op en berekent de geschatte kosten in
Amerikaanse dollars aan de hand van de resterende duur en de gepubliceerde tarieven.
Pas bij **Online verwerken** gaan de audio en de openbare namen via OpenRouter
naar een aanbieder van Whisper Large v3 Turbo. Je kunt ook eenmalig **Lokaal verwerken**
kiezen of online transcriptie in Instellingen uitvinken. Zonder prijsindicatie is
alleen de lokale optie beschikbaar. De raming is geen maximumbedrag.

Bij de vergadering staan de kosten die OpenRouter voor de opgeslagen delen
heeft gemeld. Ook een onderbroken aanvraag kan kosten opleveren. Controleer het
volledige verbruik bij OpenRouter. Bij hervatten gebruikt de app afgeronde online
delen van dezelfde opname opnieuw. Een onvoltooide lokale transcriptie begint opnieuw.

## Sprekers en sociale media

De openbare sprekerslijst van elke vergadering levert naamhints voor de
spraakherkenning en helpt de spelling controleren. Online hangt ondersteuning
voor naamhints af van de aanbieder. De app koppelt sprekers op basis van de
tijdcodes van NotuBiz. Voorzitters en wethouders krijgen hun functie als label.
Dit is geen stemherkenning. Ontbrekende markeringen, meerdere opnamen en
interrupties kunnen tot ontbrekende of onjuiste labels leiden.

De samenvatting eindigt met één conceptbericht namens PRO Heemskerk.
Klik op **Kopieer socialmediabericht** om het bericht zonder de samenvatting
te kopiëren. Controleer de tekst vóór publicatie. De app plaatst niets online.
Bij een oudere vergadering met lokaal brontranscript kun je **Bijwerken**
kiezen. De app vult de bestaande tekst waar mogelijk aan met namen en maakt
via ChatGPT nieuwe teksten. Je vorige set blijft in de werkmap bewaard.

## Automatische modelkeuze

Na aanmelding vraagt de Mac-app bij elke start de zichtbare tekstmodellen op via
Codex `model/list`. Bij meerdere opties vraagt hij het standaardmodel één keer om
een geschikt, bij voorkeur licht model aan te bevelen. Dit kost een korte aanvraag
van je Codex-tegoed. De vraag bevat alleen de modelbeschrijvingen en de taak,
zonder vergaderstukken. De app controleert of de keuze op de lijst staat.
Bij problemen met de keuze gebruikt hij het standaardmodel. Klik in Instellingen op
‘Tekstmodel’ voor de lijst, de keuze en de reden. Het advies is geen kwaliteitstest.

De keuze geldt voor de werknotities, samenvattingen en verslagen tijdens deze
sessie. De transcriptiekeuze staat hier los van. De losse opdrachtregelversie
gebruikt de standaardinstelling van Codex.

## Gebruik

De app opent op de huidige maand. Onder de kalender vind je de titel,
de status en de beschikbare pdf’s van de gekozen vergadering.
Blader met de pijlen naast het jaartal door de maanden. Vanuit een eerdere maand
ga je met **Naar deze maand** direct terug naar de huidige maand. De kalender toont openbare
vergaderingen van Heemskerk tot en met vandaag. Een vinkje markeert dagen met
verwerkte vergaderingen. De korte namen komen uit de [vergadercategorieën van
Heemskerk](https://api.notubiz.nl/organisations/2026/gremia?format=json&version=1.10.0).
RAAD staat ook voor de Begrotingsraad. BFE, MMW en RWK zijn de drie vaste commissies.
Bij aanwijzen of selecteren zie je de volledige titel. Als de categorie ontbreekt,
gebruikt de kalender de titel. Trainingen en presentaties houden hun eigen naam.
Klik op een vergaderdag en kies zo nodig het tijdstip.
‘Bron’ opent de agenda. ‘Laatst verwerkt’ springt naar de recentst verwerkte
vergadering. Via het schuifjesicoon bereik je ChatGPT en de archiefmap.

De Mac-app controleert bij het openen, bij het wisselen van maand en elk kwartier
de zichtbare maand op vergaderingen en opnamen. Met ‘Agenda vernieuwen’ in de
instellingen kun je direct controleren. Je start elke verwerking zelf.

- **Geen opname** betekent dat de bron nog geen openbare opname vermeldt.
- **Verwerken** downloadt de opname en maakt de documenten. Laat de app open.
- De voortgang onderaan blijft zichtbaar bij het bladeren. Tijdens het ophalen en
  transcriberen zie je hoeveel opnametijd is verwerkt. Het percentage geldt voor
  de betreffende stap. Bij ChatGPT zie je de taak en de verstreken tijd.
- **Stoppen** onderbreekt alleen de actieve vergadering. Afgeronde documenten
  blijven bewaard. Bij **Hervatten** blijven afgeronde online delen beschikbaar.
- **Deels verwerkt** betekent dat er al pdf’s zijn. Met ‘Aanvullen’ gebruikt de app
  een eerder transcript opnieuw en herstelt hij ontbrekende documenten.
- **Verwerkt** betekent dat alle drie de pdf’s op deze Mac staan. Klik op een titel
  om een pdf te lezen of op ‘Open map’ voor de pdf’s van die vergadering.

De bestanden staan onder `~/Gemeentevergaderingen/<vergadernummer>/`. Op een
andere Mac begint dit archief leeg. De app verstuurt het archief en de login niet
mee met de installatie. De pdf’s zijn automatisch opgesteld en kunnen herkenningsfouten
bevatten. Controleer belangrijke namen, cijfers en stemmingen in de opname.

| Bestand | Inhoud |
| --- | --- |
| `*-samenvatting.pdf` | Uitkomsten voor inwoners en één socialmediabericht voor PRO |
| `*-verslag-PRO.pdf` | Argumenten per fractie, reacties, stemmingen en toezeggingen. Een aparte afsluiting voor herkenbare bijdragen van PRO. |
| `*-transcript.pdf` | Transcript met tijdcodes en waar beschikbaar naam en partij of functie |

De app plaatst alleen de drie pdf’s in de vergadermap. Bewerkbare bronbestanden
staan apart in `~/Library/Application Support/Vergaderverslagen Heemskerk/Werkbestanden/<vergadernummer>/`.
Bij een upgrade blijft de bestaande map `~/Library/Application Support/Raadsmap/Werkbestanden/` in gebruik.
Bij de eerste start verhuist de app bestaande bronbestanden en het oude algemene
verslag naar deze locatie. Het bestaande PRO-verslag blijft behouden.
Bij nieuwe vergaderingen komen citaten uit het automatische transcript.
Controleer de woorden en de spreker aan de hand van de opname.

## Gegevens en software

De maandnaam, het jaartal en de vergadertitel volgen de [huisstijl van PRO](https://progressiefnederland.nl/content/).
De app gebruikt Trade Gothic Heavy Condensed als dit lettertype op de Mac
beschikbaar is. Anders gebruikt de app het meegeleverde Roboto Condensed Black
uit [Google Fonts](https://github.com/google/fonts/tree/main/ofl/robotocondensed)
onder de SIL Open Font License. Dit verandert de lettertypen van de pdf’s niet.

FFmpeg draait lokaal. Standaard draait ook Whisper Small lokaal. De tijdelijke audio kost ongeveer 115 MB
per uur en wordt na verwerking verwijderd. ChatGPT ontvangt de transcripttekst
voor de samenvatting, het socialmediabericht en het verslag. Lange transcripties worden in delen verwerkt.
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
`packaging/release.sh`. Dit maakt `dist/Vergaderverslagen-Heemskerk.pkg` en
`dist/Vergaderverslagen-Heemskerk.dmg`. Met `.venv/bin/python packaging/pkg.py`
maak je alleen het installatiepakket opnieuw vanuit de eerder gebouwde app.
De zelftest gebruikt
de eerste 25 seconden van een openbare opname en geen ChatGPT-tegoed.
De distributie bevat alleen de geselecteerde applicatieonderdelen, modelbestanden,
licenties en een korte installatiehandleiding. De ontwikkelomgeving en lokale
resultaten vallen buiten de schijfkopie.
