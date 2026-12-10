# Efekt tiltu v League of Legends

> **Ve zkratce:** Po sérii proher hráči **nevyhrávají méně** a **nehrají hůř**. Jejich
> winrate je dokonce o pár procentních bodů vyšší. Tilt se ale projevuje jinde, v
> **chování**: hráči po prohrách častěji mění šampiona a méně komunikují.
> Analyzovali jsme 9 058 her 118 hráčů z Emerald ligy na serveru EUNE.

## 1. O co jde

*Tilt* je v hráčské komunitě označení pro frustraci po prohře, kdy hráč hraje hůř a
rozhoduje se impulzivně. Proto se často radí „po dvou prohrách přestaň hrát“. Chtěli jsme
zjistit, jestli je tenhle efekt v datech opravdu vidět a jak je velký.

| | Hypotéza | Jak ji měříme |
|---|---|---|
| **H1** | Po ≥ 2 prohrách v řadě má hráč nižší winrate a horší individuální výkon než po výhře. | výhra/prohra, index výkonu |
| **H2** | Horší je to, když hráč po prohře hned skočí do další hry (*rage-queue*). | prohra × délka pauzy |
| **H3** | Tilt se projeví v chování: střídání šampionů, hra mimo hlavní roli, pingy, surrendery. | změny chování mezi hrami |

A k tomu jedna otázka, bez které nejde výsledky správně číst: **kdo po prohře vůbec hraje dál?**

## 2. Data

Data pocházejí z oficiálního Riot Games API. Z každé divize ligy Emerald I–IV na serveru
EUNE jsme stáhli první dvě stránky žebříčku (LEAGUE-V4, 4 × 410 = 1 640 hráčů). Z nich
jsme ponechali aktivní hráče se ≥ 100 hrami v aktuální sezóně (1 008) a z těch jsme
náhodně vylosovali 120 (pevný seed). U každého jsme stáhli posledních 80 her v Ranked
Solo/Duo.

**Pozor na reprezentativnost:** losovali jsme jen z prvních dvou stránek každé divize, ne
z celé ligy, a v jakém pořadí API hráče vrací, není zdokumentované. Vzorek je tedy náhodný
v rámci tohoto výběru, ne nutně reprezentativní pro celý Emerald. Navíc obsahuje jen hráče,
kteří jsou v Emeraldu *teď*; kdo z něj spadl, ve vzorku chybí.

**Proč jen jeden tier?** Hráči jsou si podobní úrovní, takže rozdíly ve skillu nepřebijí to,
co hledáme. Emerald je zároveň dost velká liga a hráči v ní mají dlouhou historii.

**Proč 120 × 80?** Vývojářský API klíč povoluje 100 požadavků za 2 minuty a platí 24 hodin.
Stažení ~9 400 zápasů trvalo zhruba 3 hodiny. Jestli takový vzorek na odhalení tiltu
stačí, jsme si ověřili simulací (kap. 4.4). Odpověď zní: na velký efekt ano, na malý ne.

**Výsledný dataset** (po vyřazení 301 remaků, tj. her kratších než 5 minut):

| | |
|---|---|
| hráčů | 118 (u 2 z 120 vrátilo API prázdný seznam ranked her) |
| her | 9 058, medián 78 na hráče |
| období | leden – listopad 2026 (patche 16.1–16.23); u typického hráče 80 her ≈ 2,5 měsíce |
| her na hráče | většinou 76–80 (po vyřazení remaků); u 2 hráčů API vrátilo jen 33 a 45 zápasů, ponechali jsme je |
| celkový winrate | 51,5 % |

**Pseudonymizace:** identifikátory hráčů a zápasů jsou nahrazeny solenými jednosměrnými
hashi (SHA-256) a herní jména se vůbec neukládají. Sůl ani surová data z API nejsou
součástí odevzdání. Nejde o plnou anonymizaci: v datech zůstávají časy her a šampioni,
podle kterých by šlo hru teoreticky dohledat.

## 3. Jak měřit tilt — klíčová rozhodnutí

### 3.1 Výsledek hry nestačí, potřebujeme i výkon

O výhře rozhoduje 10 hráčů, takže výsledek jednotlivce silně zašumí spoluhráči.
Tiltnutý hráč může vyhrát, protože ho tým „odnesl“. Proto sledujeme i
**individuální výkon**: smrti, KDA, farmu, zlato, damage, vision score a podíl na zabitích.
Všechno přepočítáme na minutu hry.

Tyto metriky se ale nedají jen tak sčítat. Support skoro nefarmí, jungler má jiné KDA
než ADC a někdo je prostě celkově lepší. Každou metriku proto převádíme na
**„o kolik byl hráč lepší nebo horší než jeho vlastní průměr na této pozici“** (z-score).
Jejich průměr tvoří **index výkonu**, kde 0 znamená běžnou hru daného hráče.

*Kontrola smysluplnosti:* index výkonu odliší výhru od prohry s AUC 0,76. Výkon tedy měří,
ale s výsledkem není totožný. Zkusili jsme i váhy metrik spočítané statisticky (PCA).
Korelace s prostým průměrem je 0,99 a závěry vychází stejně, takže na volbě vah nezáleží.

![](../reports/figures/eda_perf_index_by_win.png)

### 3.2 Co je „série proher“: pomůže session

Prohra včera večer a prohra před pěti minutami jsou pro tilt dvě úplně jiné věci.
Hry proto skládáme do **sessions**, tedy úseků hraní bez delší pauzy.

Kde ale session končí? Podívali jsme se na rozdělení pauz mezi hrami:

![](../reports/figures/eda_gap_distribution.png)

Polovina pauz je kratší než 20 minut: hráč dohraje, chvíli počká ve frontě a hraje dál.
Čtvrtina pauz je delší než 17 hodin. Mezi 20 minutami a hodinou je prázdné „údolí“,
kam spadá jen asi 8 % pauz. **Práh 30 minut** tedy přirozeně odděluje „hraje dál“ od
„vrátil se jindy“. Pro jistotu jsme celou analýzu zopakovali i s prahy 20, 45 a 60 minut
(kap. 5.1).

Sledujeme proto série dvojího druhu:
* **série v celé historii**: posledních N her skončilo prohrou bez ohledu na pauzy;
* **série v session**: N proher v rámci jednoho hraní, což je „pravý“ tilt.

**Praktický problém:** sessions jsou krátké, průměrně 2,1 hry, a téměř polovina z nich má
jen jednu hru. Her, kterým předchází ≥ 2 prohry *ve stejné session*, je jen **512**
(5,7 %). To je hlavní limit celé práce.

## 4. Metodika — proč nestačí jeden χ² test

Naivní postup by byl porovnat winrate her „po 2 prohrách“ a „po výhře“ χ² testem.
Má to ale tři háčky:

1. **Hry nejsou nezávislé.** Každý hráč přispívá ~80 hrami. Test, který s nimi zachází
   jako s 9 000 nezávislými pozorováními, je příliš optimistický.
2. **Rozdíly mezi hráči.** Slabší hráči mají víc sérií proher *a zároveň* nižší winrate.
   Bez kontroly by rozdíl ve skillu vypadal jako tilt.
3. **Zkreslení z podmiňování na sérii** (Miller & Sanjurjo, 2018). Tohle je nejméně
   intuitivní. I když jsou hry úplně nezávislé, v konečné posloupnosti her **nevychází**
   průměrný winrate „po sérii proher“ stejný jako „po výhře“. Stejná chyba vedla
   desítky let k mylnému závěru, že „horká ruka“ v basketbalu neexistuje.

Proto testujeme ve čtyřech krocích, od nejjednoduššího k nejdůkladnějšímu. Každý
další krok řeší problém, který ten předchozí ignoruje:

| krok | metoda | co řeší |
|---|---|---|
| 1 | χ² a Mann-Whitney + Holmova korekce na mnohonásobné testování | jen popis a velikost efektu |
| 2 | **párový test přes hráče**: každý hráč se srovnává sám se sebou | závislost her, rozdíly mezi hráči (zkreslení ze sérií je tu ale největší, viz 5.1) |
| 3 | **permutační test uvnitř hráče** | všechno výše + zkreslení ze sérií |
| 4 | regrese se standardními chybami po hráčích | současná kontrola dalších vlivů (pozice, pořadí hry v session…) |

K permutačnímu testu navíc počítáme **interval spolehlivosti** (kap. 4.3), protože p-hodnota
říká jen, *zda* efekt je, ne *jak velký* může být.

### 4.1 Permutační test: nejdůležitější nástroj

Myšlenka: kdyby tilt neexistoval, nezáleželo by na tom, *v jakém pořadí* hráč vyhrával a
prohrával. U každého hráče proto necháme časy, sessions a počet výher stejné a
**náhodně přeházíme, která hra skončila jak**. Pak znovu spočítáme série a rozdíl winrate.
Po 5 000 opakováních víme, jak vypadá rozdíl „čistě náhodou“.

To dává dvě věci najednou:
* **p-hodnotu**, tedy jak neobvyklý je skutečný rozdíl;
* **velikost zkreslení ze sérií**, tedy průměr náhodných rozdílů. Ten od pozorovaného
  rozdílu odečteme a dostaneme opravený efekt.

![](../reports/figures/h1_permutation_null.png)

### 4.2 Ověření metodiky simulací

Než jsme výsledkům uvěřili, vyzkoušeli jsme testy na datech, **kde známe pravdu**.
Vzali jsme skutečnou časovou strukturu našich dat (stejní hráči, stejné časy a sessions)
a výsledky her jsme vygenerovali znovu. Každý hráč dostal svůj winrate a po ≥ 2 prohrách
v session jsme mu šanci uměle snížili o 0, 2, 3, 5 nebo 10 procentních bodů.
Každý scénář jsme zopakovali 100×.

| skutečný tilt | jak často ho test najde (série v session) | (série v celé historii) |
|---|---|---|
| 0 p.b. (žádný) | 5 % ← správně, test „neplaší“ | 9 % |
| −2 p.b. | 16 % | 14 % |
| −3 p.b. | 31 % | 19 % |
| −5 p.b. | 63 % | 28 % |
| −10 p.b. | 99 % | 63 % |

![](../reports/figures/sim_power.png)

**Co z toho plyne:**
* Test na sérii v session je správně kalibrovaný: když efekt neexistuje, zamítá v 5 %
  případů. Varianta přes celou historii zamítá v 9 % případů, tedy o něco častěji, než by
  měla; její p-hodnoty proto bereme opatrněji.
* **Velký tilt (≥ 10 p.b.) by test našel téměř jistě. Malý (2–3 p.b.) by snadno přehlédl.**
* Test přes celou historii má menší sílu, protože tilt „ředí“: míchá série přes noc
  se sériemi v jedné session.
* Prostý χ² test je v simulaci také kalibrovaný a dokonce silnější (79 % vs. 63 % při
  poklesu o 5 p.b.). Simulace totiž generuje hry jako nezávislé, takže předpoklady χ² testu
  v ní platí. V reálných datech zaručené nejsou (hry jednoho hráče, matchmaking) a χ² test
  neodečítá zkreslení ze sérií. Permutační test proto volíme kvůli robustnosti, ne kvůli síle.
* Simulace nemá matchmaking a simulovaní hráči se ve winrate liší víc než skuteční. Čísla
  síly jsou proto orientační, v realitě bude síla spíš nižší.

Síla je ale úvaha *před* daty: říká, co bychom mohli najít. Z nevýznamného výsledku
z ní nelze vyvodit, jak velký efekt je vyloučený. K tomu slouží interval spolehlivosti.

### 4.3 Interval spolehlivosti: jak velký efekt data připouštějí

95% interval spolehlivosti počítáme **bootstrapem přes hráče**: 5 000× náhodně vybereme
118 hráčů s opakováním (posloupnost her každého hráče zůstane celá, takže závislost her
uvnitř hráče je zachovaná), spočítáme rozdíl winrate a od mezí odečteme zkreslení ze sérií
změřené permutačním testem. Pokud dolní mez leží nad −5 p.b., je pokles winrate o 5 p.b.
a víc s daty neslučitelný (stejná logika jako u testu ekvivalence).

## 5. Výsledky

### 5.1 H1 — Vyhrávají hráči po sérii proher méně? **Ne.**

![](../reports/figures/h1_winrate_by_streak.png)

Graf ukazuje opak toho, co bychom čekali. Po dvou prohrách v řadě je winrate **54,8 %**,
po výhře **50,4 %**. Všechny čtyři kroky analýzy ukazují stejným směrem:

| krok | rozdíl winrate (≥ 2 prohry − po výhře) | p |
|---|---|---|
| 1. prosté srovnání (celá historie) | +3,1 p.b. | 0,02 (po Holmově korekci 0,17) |
| 2. každý hráč sám se sebou (nejvíc zkreslené, viz níže) | +5,1 p.b. (u 65 % hráčů kladný) | < 0,001 |
| 3. permutační test, celá historie, opraveno o zkreslení | +2,5 p.b. | 0,046 |
| 3. permutační test, **v rámci session** | +1,1 p.b. | 0,62 |
| 4. regrese: prohra v minulé hře | šance na výhru o ~10 % vyšší (OR 1/0,90) | 0,01 |

**Jak velký efekt data připouštějí (kap. 4.3):**

| | opravený rozdíl | 95% interval spolehlivosti |
|---|---|---|
| winrate, v rámci session | +1,1 p.b. | −3,5 až +6,2 p.b. |
| winrate, celá historie | +2,5 p.b. | +0,1 až +5,0 p.b. |
| index výkonu, v rámci session | +0,03 SD | −0,02 až +0,08 SD |
| index výkonu, celá historie | +0,02 SD | −0,01 až +0,05 SD |

Pokles winrate o 5 p.b. a víc tedy leží mimo interval i v rámci session, kde je dat
nejméně. Pokles o 2–3 p.b. ale vyloučit nemůžeme.

**Jak číst jednotlivé kroky.** Párový test (krok 2) vychází nejsilněji, ale je to nejvíc
zkreslený krok, ne nezávislé potvrzení. Počítá winrate každého hráče zvlášť z několika
málo her a zkreslení ze sérií je právě u krátkých posloupností největší; párový test ho
neodečítá. Za hlavní výsledek proto považujeme permutační test a interval spolehlivosti.
Významný výsledek pro celou historii (p = 0,046) je navíc spíš stopou matchmakingu než
„anti-tiltu“: nulová hypotéza „pořadí výsledků nehraje roli“ porušuje i matchmaking.

![](../reports/figures/h1_per_player_diff.png)

**Index výkonu** se chová stejně: po sérii proher je o 0,02–0,04 SD *lepší*, ale
nevýznamně (p = 0,24–0,30 v permutačním testu).

Zkreslení ze sérií (kap. 4) se v datech skutečně objevilo: +0,6 p.b. u winrate a
+0,01 SD u výkonu. Je malé, ale bez korekce by efekt mírně nadsadilo.

**Proč je winrate po prohrách vyšší?** Nejpravděpodobnějším vysvětlením je
**MMR kompenzace**. Po prohrách klesne hráči skryté hodnocení a matchmaking mu přidělí
slabší soupeře. Regrese, kde *výhra* v minulé hře šanci na další výhru snižuje (OR 0,90),
je jen tentýž jev (záporná závislost po sobě jdoucích her) popsaný jinak, nikoli nezávislý
důkaz. Nezávislou stopu dává rozptyl winrate mezi hráči: směrodatná odchylka winrate je
4,9 p.b., kdežto samotná náhoda by při ~77 hrách na hráče dala 5,7 p.b. Hráči se tedy liší
*méně*, než by odpovídalo čisté náhodě, což sedí na systém, který je aktivně drží kolem 50 %.
Přímý důkaz (MMR soupeřů v době hry) API neposkytuje. Pro tilt to znamená, že případný malý
pokles výkonu matchmaking „přebije“.

Regrese ukazuje ještě jeden efekt, který s tiltem nesouvisí: **první hra session** se
vyhrává o něco méně často (OR 0,88, p = 0,02), třeba kvůli „rozehrání“.

**Ověřovali jsme alternativní vysvětlení:**
* **Regrese k průměru?** Pokud byl hráč v minulé hře neobvykle špatný, příští hra bude
  „normálnější“ i bez jakékoli psychologie. To by vypadalo jako zlepšení po prohře.
  Výkon v po sobě jdoucích hrách ale prakticky nekoreluje (koeficient 0,01, p = 0,37) a
  přidání minulého výkonu do regrese výsledek nemění. **Regrese k průměru to není.**
* **Libovolná volba prahu session?** S prahy 20, 30, 45 a 60 minut vychází efekt na
  winrate vždy kladný (+1,1 až +2,7 p.b.) a nevýznamný. Efekt na výkon s delším prahem
  roste (z +0,02 na +0,05 SD), opět ale *kladně*.
* **Délka série?** Po 1 prohře je rozdíl +1,6 p.b., po 2 prohrách +1,1 p.b., po 3 prohrách
  −5,5 p.b. Poslední číslo je jediné záporné, ale stojí na pouhých 142 hrách a
  není významné (p = 0,16). Je to stopa, ne důkaz.

### 5.2 H2 — Škodí hrát hned po prohře? **Ne.**

Porovnali jsme hry po prohře podle toho, jak rychle hráč pokračoval: návrat do 30 minut
(tj. ve stejné session) vs. po pauze delší než 30 minut.

![](../reports/figures/h2_gap.png)

Winrate po prohře je 53,5 % při návratu do 30 minut a 51,9 % po pauze (p = 0,29). Výkon se
neliší vůbec (p = 0,94). Rozhodující je ale srovnání s hrami po výhře: kdyby rychlý návrat
škodil kvůli tiltu, musel by škodit víc po prohře než po výhře. To v regresi nevychází
(interakce prohra × rychlý návrat p = 0,70). Nevychází to ani při přísnější definici, kdy
za „okamžitý návrat“ bereme pauzu do 10 minut a srovnáváme s pauzou nad 30 minut
(p = 0,41).

### 5.3 H3 — Mění hráči po prohrách chování? **Ano.**

| chování | po výhře | po ≥ 2 prohrách v session | p (Holm) |
|---|---|---|---|
| jiný šampion než minule | 58,8 % | **78,5 %** | < 0,001 |
| hraje svou hlavní roli | 71,7 % | **63,3 %** | 0,002 |
| pingy (oproti vlastnímu průměru) | 0,00 SD | **−0,19 SD** | < 0,001 |
| tým se vzdal (surrender) | 9,1 % | 8,4 % | 1,0 |

Se sérií proher se změny stupňují: po třech a více prohrách mění šampiona 81 % hráčů.

**Námitka:** hra po dvou prohrách v session je nutně třetí a další hra v pořadí. Hráči
možná mění šampiony prostě proto, že hrají déle. Proto jsme v regresi kontrolovali pořadí
hry v session:
* **střídání šampionů**: už samotná prohra zvyšuje šanci na změnu ~1,8× a druhá prohra
  v řadě ještě o dalších 40 % (p = 0,007). Pořadí hry vliv nemá. **Efekt platí.**
* **pingy**: po sérii proher o 0,13 SD méně i po kontrole (p = 0,008). Hráči spíš
  „zmlknou“, než aby zahlcovali tým pingy. **Efekt platí.**
* **hlavní role**: souvisí s jednou prohrou a s délkou session, samotná série už nic
  nepřidává. Roli navíc z velké části přiděluje matchmaking (autofill), takže **efekt
  nepřipisujeme tiltu**.

### 5.4 Kdo po prohře pokračuje?

![](../reports/figures/selection_continue.png)

Po výhře hraje do 30 minut další hru 56,4 % hráčů, po prohře jen 50,5 % (p < 0,001).
Po jedné prohře klesá šance na pokračování o 20 %, po dvou o 30 %.

To je důležité pro interpretaci H1. Do skupiny „po 2 prohrách“ se dostanou jen hráči,
kteří se *rozhodli* hrát dál. Pravděpodobně jsou to ti, kteří se cítí v pohodě, zatímco
ti nejvíc frustrovaní odešli. Výsledek H1 tak platí pro **hráče, kteří pokračují**.
O tom, jak by hráli ti, kteří skončili, data nic neříkají.

### 5.5 Dá se výsledek další hry předpovědět?

Vyzkoušeli jsme, zda modely (logistická regrese, Random Forest, XGBoost) dokážou
předpovědět výhru **jen z informací známých před hrou**: série, pauza, pořadí v session,
změna šampiona, role, denní doba. Validace probíhala tak, že model nikdy neviděl hry
hráče, na kterém byl testován.

| model | AUC | log-loss (nižší = lepší) |
|---|---|---|
| hádání podle průměru | 0,500 | 0,6927 |
| logistická regrese | **0,530** | **0,6915** |
| Random Forest | 0,515 | 0,6939 |
| XGBoost | 0,514 | 0,6956 |

Jen logistická regrese baseline nepatrně překonala. Složitější modely jsou dokonce
*horší* než hádání, protože se učí šum. Nejvíc informace nese, zda hráč hraje svou hlavní
roli. Série proher mezi důležitými proměnnými není. **Výsledek hry se z historie
hráče předpovědět nedá**, což odpovídá tomu, že matchmaking cílí na 50 %.

![](../reports/figures/model_lr_coefficients.png)

### 5.6 Existují hráči náchylnější k tiltu? Nedá se poznat (slepá ulička)

Plán byl spočítat každému hráči „citlivost na tilt“ a hráče podle ní seskupit. Nejdřív
jsme ale ověřili, zda je taková míra spolehlivá. Spočítali jsme ji zvlášť z lichých a
sudých sessions a obě poloviny zkorelovali. Korelace vyšla **−0,10** (pro winrate) a
**0,00** (pro výkon). Z 80 her se citlivost jednotlivce na tilt změřit nedá, je to čistý
šum.

Chování hráčů je naopak velmi stabilní (korelace polovin 0,69–0,83, po Spearman–Brownově
přepočtu na celá data 0,82–0,90): zda po prohře pokračuje,
zda mění šampiona, jak dlouhé má sessions. Podle něj se hráči slabě dělí do dvou skupin:
* **„krátké sessions“** (65 hráčů): po prohře většinou končí, sessions ~1,8 hry;
* **„grindeři“** (53 hráčů): po prohře ve 2/3 případů pokračují, sessions ~3 hry.

Obě skupiny mají stejný winrate a podobný rozdíl po sérii proher. Ani ti, kdo po
prohrách hrají dál, na tom nejsou viditelně hůř.

## 6. Interpretace a omezení

**Co říkáme:** u hráčů ligy Emerald, kteří po sérii proher pokračují, se šance na výhru
**nesnižuje**. 95% interval spolehlivosti pro rozdíl winrate v rámci session je −3,5 až
+6,2 p.b., takže pokles o 5 p.b. a víc data vylučují, pokles o 2–3 p.b. ne. Výkon se
nezhoršuje. Mění se ale chování: víc střídání šampionů,
méně komunikace.

**Co neříkáme:** že tilt neexistuje. Výsledky mohou zakrývat tři věci:
* **MMR kompenzace.** Matchmaking po prohrách dává slabší soupeře a malý tilt tím vyrovná.
  Winrate je tak spíš měřítkem „systém + hráč“ než hráče samotného. Index výkonu je vůči
  tomu odolnější jen částečně (proti slabším soupeřům se hraje snáz). Ověřit by to šlo
  přes rank soupeřů, ale API vrací jen jejich *aktuální* rank, ne hodnocení v době hry.
* **Výběr hráčů.** Nejvíc frustrovaní hráči pravděpodobně přestanou hrát a do dat se
  nedostanou (kap. 5.4).
* **Malý počet sérií.** Sessions jsou krátké, takže her po ≥ 2 prohrách v session je jen
  512. Interval spolehlivosti je proto široký a malý efekt (2–3 p.b.) vyloučit nemůžeme.

**Další omezení:**
* **Kauzalita.** Jde o observační data, nevíme *proč* hráč změnil šampiona. Může to být
  frustrace, ale i racionální reakce na meta nebo složení týmu.
* **Duo partneři.** API neříká, zda hráč hrál sám, nebo s kamarádem.
* **Krátká historie.** Známe jen posledních 80 her, takže série na začátku jsou useknuté.
* **Sessions jen z ranked her.** Stahujeme jen frontu Ranked Solo/Duo. Pokud hráč mezi
  dvěma rankedy hrál normálku, ARAM nebo Flex, nevidíme to: session se tím může rozdělit,
  nebo naopak dvě ranked hry spojit „přes“ jinou hru. Citlivostní analýza prahů 20–60 minut
  to pokrývá jen částečně; přesnější by bylo stáhnout hry ze všech front.
* **Mnoho variant testu.** Efekt jsme počítali v řadě variant (délka série k = 1/2/3, série
  v session i v celé historii, dva baseliny, čtyři prahy session, dva indexy výkonu).
  Holmova korekce pokrývá jen popisný krok 1. Závěr proto nestavíme na jednotlivé
  p-hodnotě (např. p = 0,046), ale na tom, že všechny varianty ukazují stejný směr a
  interval spolehlivosti vylučuje velký pokles. Čistší by bylo předem určit jeden hlavní
  test (série v session, k = 2) a ostatní brát jako explorativní.
* **Zobecnění.** Výsledky platí pro jeden tier, jeden server a jedno období, a to pro
  hráče z prvních dvou stránek žebříčku každé divize (kap. 2).
* **Hlavní role** (`is_main_position`) je nejčastější pozice hráče spočítaná z celé
  jeho historie, tedy i z her, které teprve přijdou. V predikci (kap. 5.5) jde proto
  o drobný únik informace z budoucnosti.

## 7. Slepé uličky a co nás překvapilo

* **Očekávali jsme pokles winrate, našli jsme vzestup.** Kvůli tomu jsme přidali kontroly
  regrese k průměru, různých prahů session a délky série. Výsledek všechny přežil.
* **Síla testu je menší, než jsme odhadovali.** První simulace na *vymyšlené* časové
  struktuře (sessions 1–6 her) slibovala odhalení efektu −5 p.b. v ~90 %. Na skutečné
  struktuře je to 63 %, protože skutečné sessions jsou kratší. Poučení: simulovat na
  skutečné struktuře dat.
* **Clustering podle citlivosti na tilt** se ukázal jako nesmyslný, protože míra je
  nespolehlivá (kap. 5.6). Bez kontroly spolehlivosti bychom pečlivě popisovali shluky šumu.
* **Proměnné, které nešlo použít.** Údaje o přidělení role matchmakingem (autofill) a o
  AFK hráčích existují jen v novějších patchích (chybí u 21–41 % her). „Early surrender“
  je ve skutečnosti hlasování o remaku a remaky jsme vyřadili.
* **Technické zádrhele při sběru dat:** chyba v časových jednotkách dávala nesmyslný počet
  her za 24 h (odhaleno ruční kontrolou jednoho hráče) a API občas odmítalo požadavky
  kvůli limitu, proto běží klient s rezervou.

## 8. Závěr

Rada „po dvou prohrách přestaň“ v datech oporu nemá, alespoň pokud jde o šanci na výhru.
Hráči ligy Emerald, kteří po sérii proher pokračují, vyhrávají stejně často nebo
dokonce o něco častěji. Nejspíš díky tomu, že je matchmaking po prohrách páruje se
slabšími soupeři. Jejich individuální výkon se také nezhoršuje.

Tilt se ale projevuje jinde: po sérii proher hráči výrazně častěji mění šampiona a
méně komunikují s týmem. Navíc ti nejvíc frustrovaní pravděpodobně raději přestanou
hrát, takže „tilt na výsledku“ z dat částečně mizí sám.

Metodicky práce ukazuje, proč na takovou otázku nestačí jednoduchý test. Bez permutačního
testu bychom přehlédli zkreslení ze sérií. Bez intervalu spolehlivosti bychom nevěděli, jak
velký efekt data připouštějí, a simulace ukázala, jak málo síly krátké sessions dávají.
A bez kontroly spolehlivosti bychom shlukovali šum.

## Literatura

* Miller, J. B., & Sanjurjo, A. (2018). Surprised by the Hot Hand Fallacy? A Truth in the
  Law of Small Numbers. *Econometrica*, 86(6), 2019–2047.
* Riot Games Developer Portal: https://developer.riotgames.com/apis
