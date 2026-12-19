# Skoleintra til Home Assistant

Viser beskeder, opslag, lektier og ugeplaner fra ForældreIntra i Home Assistant, med den fulde tekst og ikke kun overskrifter.

> **Uofficiel.** Projektet har ingen forbindelse til leverandøren af ForældreIntra. Der findes ingen officiel API, så integrationen læser de samme sider som en browser. Den kan holde op med at virke, når siderne ændres.

## Krav

- Home Assistant 2026.10 eller nyere
- Et ForældreIntra-login med **brugernavn og adgangskode**. MitID og UNI-Login virker ikke.

## Installation

**Markedspladsen (HACS):** [![Åbn i HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=glitnerhal&repository=ha-skoleintra&category=integration)
eller tilføj `https://github.com/glitnerhal/ha-skoleintra` som brugerdefineret repository af typen *Integration*. Hent Skoleintra, og genstart Home Assistant.

**Manuelt:** Kopiér mappen `custom_components/skoleintra` til `config/custom_components/`, og genstart Home Assistant.

Gå derefter til **Indstillinger → Enheder og tjenester → Tilføj integration**, og vælg **Skoleintra**. Skolens navn er første del af adressen, fx `minskole` for `minskole.m.skoleintra.dk`.

## Det får du

Der oprettes én enhed pr. barn og én fælles enhed. Her er `sofie` et eksempel på et barns navn.

| Entitet | Indhold |
| --- | --- |
| `sensor.skoleintra_beskeder` | Antal beskeder den seneste uge. Attributten `beskeder` har den fulde tekst for den seneste måned. |
| `sensor.skoleintra_beskeder_sofie` | Det samme for ét barn |
| `sensor.skoleintra_opslag` | Antal opslag den seneste uge. Attributten `opslag` har den fulde tekst for alle opslag, der hænger på opslagstavlen. |
| `sensor.skoleintra_opslag_sofie` | Det samme for ét barn |
| `sensor.skoleintra_lektier` | Antal lektier, der mangler. Attributten `lektier` har teksterne. |
| `todo.skoleintra_lektier_sofie` | Lektier som huskeliste, der kan krydses af |
| `sensor.skoleintra_ugeplan_sofie` | Ugeplanen for denne og næste uge i attributten `planer` |
| `sensor.skoleintra_sidst_hentet` | Seneste hentning. Attributten `fejl` viser, hvad der gik galt. |

Der hentes nyt hver halve time mellem kl. 6 og 22.

## Push ved nye beskeder og opslag

[![Importér blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fglitnerhal%2Fha-skoleintra%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fskoleintra%2Fbeskeder_og_opslag.yaml)

Blueprintet **Skoleintra – nye beskeder og opslag som push** sender nye beskeder og opslag til en eller flere telefoner med Home Assistant-appen, med barnets navn, emne, afsender og tekst. Om aftenen og natten kan de komme uden lyd, og du kan vælge en side i Home Assistant, der åbnes, når man trykker på beskeden.

## Lektier til i morgen

[![Importér blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Fglitnerhal%2Fha-skoleintra%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fskoleintra%2Flektier_til_i_morgen.yaml)

Blueprintet **Skoleintra – lektier til i morgen** sender på et fast tidspunkt de lektier, der skal være lavet til næste dag. Afkrydsede lektier kommer ikke med, og er der ingen, sendes der ikke noget.

## Eksempel-dashboard

[`examples/dashboard.yaml`](examples/dashboard.yaml) er et dashboard med én sektion pr. barn: lektier, de seneste beskeder og opslag og ugeplanen. Indsæt det i et nyt dashboard via den rå konfigurationseditor, og søg-og-erstat `sofie`/`Sofie` og `emil`/`Emil` med dine børns navne. Alle, der kan se dashboardet, kan læse beskederne.

## Selv at bygge automationer

Hændelsen `skoleintra_ny_besked` sendes ved hver ny besked med `besked_id` og `boern`. Teksten står ikke i hændelsen, så den ikke havner i historikken. Slå den op på sensoren:

```yaml
- variables:
    besked: >
      {{ (state_attr('sensor.skoleintra_beskeder', 'beskeder') or [])
         | selectattr('id', 'eq', trigger.event.data.besked_id) | first | default({}) }}
```

Nye opslag sender `skoleintra_nyt_opslag` med `opslag_id` og `boern`. Teksten findes på `sensor.skoleintra_opslag` i attributten `opslag` med felterne `titel` og `tekst`. Gælder et opslag flere børn, kommer der kun én hændelse. Der kommer ingen ny hændelse, når et opslag rettes.

## Privatliv

- Integrationen sender kun dit login, og kun til `*.skoleintra.dk` over https. Den svarer ikke på beskeder og bekræfter aldrig kontaktoplysninger.
- Login gemmes i Home Assistant ligesom for andre integrationer.
- Teksten i beskeder og opslag gemmes hverken på disken eller i Home Assistants historik. Kun id'er og afkrydsede lektier gemmes.
- Filen fra **Download diagnostik** indeholder antal, feltnavne og fejl, men ikke navne, tekster eller login. Kig den alligevel igennem, før du deler den.

Beskeder og opslag kan indeholde oplysninger om andres børn. Del dem ikke i fejlmeldinger.

## Begrænsninger

- Vedhæftede filer vises kun med navn. De skal åbnes i ForældreIntra.
- Lektier, der krydses af, bliver kun krydset af i Home Assistant.
- Ugeplaner findes kun, hvis skolen bruger dem. De er endnu ikke afprøvet på en skole, der gør.
- Kun de opslag, der vises på første side af opslagstavlen, hentes.

## Test

```bash
pip install -r requirements_test.txt
pytest
```

Alle navne, beskeder og lektier i testene er opdigtede.

## Licens

MIT. Formatet for lektier og ugeplaner bygger på [CagosDk/ha-foraeldreintra](https://github.com/CagosDk/ha-foraeldreintra), også MIT. Se [NOTICE](custom_components/skoleintra/NOTICE).
