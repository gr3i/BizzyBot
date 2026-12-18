## Browse Channels vs. BizzyBot

Pro zajímavost jsem porovnal nativní vyhledávání místností na Discordu s naším vyhledávačem v <#1582713969116717146>.

### Porovnání funkcí
```
Funkce                    Discord  BizzyBot
-------------------------------------------
Přesná shoda                 ✅       ✅
Prefix matching              ✅       ✅
Substring matching           ✅       ✅
Subsequence matching         ❔       ❌
Prohledávání popisků         ✅       ✅
Ignorování velkých písmen    ✅       ✅
Ignorování diakritiky        ❌       ✅
Tolerance překlepů           ❌       ✅
Řazení podle relevance       ❔       ✅
Bodové hodnocení             ❔       ✅
Přímý přechod na mobilu      ❌       ✅
Hledání při Show All         ❌       ✅
Respektování oprávnění       ✅       ✅
Automatická aktualizace      ✅       ✅
Soukromí výsledků            ✅       ✅
```
-# Výsledky vycházejí z praktického testování. ? = neověřeno.

### Jak jednotlivé funkce fungují?

**Exact matching (přesná shoda)**
- `PRAP` → `prap-public`

**Prefix matching (shoda začátku)**
- `PRA` → `prap-public`

**Substring matching (shoda uvnitř řetězce)**
- `RAP` → `prap-public`

**Subsequence matching (shoda podposloupnosti)**
- Discord při zadání `RAP` našel také `pra-private`, pravděpodobně díky ignorování oddělovacích znaků (`ra-p`) nebo porovnávání nesousedících znaků.
- BizzyBot toto nepodporuje, ale šlo by to implementovat. <:koteseni:1361038813719302175>

**Case-insensitive search (velikost písmen)**
- `PRAP`, `Prap` a `prap` jsou vyhodnocovány stejně.

**Accent-insensitive search (diakritika)**
- BizzyBot vyhodnocuje `Právo` a `Pravo` stejně, zatímco Browse Channels měl s diakritikou při testování problémy.

**Fuzzy matching (tolerance překlepů)**
- `prvo` → `pravo` (88,9 %).
- `pravoo` → `pravo` (90,9 %).
- BizzyBot toleruje překlepy od čtyř znaků při podobnosti alespoň 84 %. U Browse Channels se tolerance při testování neprojevila.

**Relevance scoring (bodové hodnocení)**
```
Přesná shoda zkratky      100 bodů
Přesná shoda názvu         96 bodů
Prefix zkratky             90 bodů
Prefix slova               85 bodů
Prefix více slov           82 bodů
Podřetězec v textu         80 bodů
Podřetězec ve zkratce      75 bodů
Fuzzy matching zkratky     55 bodů
Fuzzy matching textu    50–60 bodů
```
Při zadání `PRA` umístí BizzyBot místnosti `pra-private` a `pra-public` na první pozice, zatímco Browse Channels zobrazuje výsledky podle kategorií. Řazení podle relevance tak dělá výsledky přehlednější.

**Výpočet bodů a podobnosti**

Bodové váhy jsou stanoveny ručně podle priority jednotlivých typů shod. Lze je upravovat podle výsledků v praxi. Body se nesčítají.

Fuzzy matching využívá `SequenceMatcher` (modifikovaný Ratcliff–Obershelp algoritmus):

`R = (2 × M) / (|A| + |B|)`

- `M` – počet znaků v nalezených shodných blocích.
- `|A|`, `|B|` – délky řetězců.
- `R` – podobnost od 0 do 1.

Příklad porovnání `prvo` a `pravo`:
- Podobnost: `(2 × 4) / (4 + 5) = 88,9 %`
- Body: `int(60 × 0,889) = 53`

Váha 60 zajišťuje, že fuzzy matching nepředběhne přesné ani částečné shody.

- **Minimum bodů:** 50 ze 100 (odpovídá 84% podobnosti při fuzzy matchingu).
- **Maximum zobrazených místností:** 15 pro zachování přehlednosti.

### Další výhody

- **Mobilní zařízení:** Kliknutím na výsledek se uživatel dostane přímo do místnosti bez hledání mezi kategoriemi.
- **Show All Channels:** BizzyBot umožňuje vyhledávat i při zapnuté této možnosti, na rozdíl od Browse Channels v testovaném rozhraní.

### Informace pro Mod tým

Pokud někomu nefunguje tlačítko **Vyhledat předmět**, pravděpodobně používá tlačítko pod staršími výsledky.

Tato tlačítka mají časový limit 15 minut neaktivity, aby se interaktivní komponenty zbytečně nehromadily v RAM bota.

Stačí odstranit staré výsledky pomocí **Dismiss message** a použít původní tlačítko v <#1582713969116717146>, které nemá časové omezení.

-# Vyhledávač nepoužívá AI ani externí databázi. Pracuje přímo s aktuálním seznamem místností uloženým v RAM bota.