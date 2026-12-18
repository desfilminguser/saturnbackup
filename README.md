# Desfilming Backup

App d'escriptori (Mac i Windows) per bolcar targetes de càmera amb còpia verificada.

## Què fa

- **Només llegeix la targeta.** No hi escriu, ni reanomena, ni esborra mai res.
- **Copia a diversos destins alhora** (fins a 4: discos externs, disc de pospo, NAS). Llegeix la targeta un sol cop i n'escriu el contingut a tots els destins.
- **Verifica cada còpia.** Calcula el hash xxHash64 de l'original mentre copia i després torna a llegir cada còpia del destí per comparar-la. Si no coincideix, ho reintenta (fins a 2 cops) i, si continua fallant, ho marca com a error.
- **Evita duplicats.** Si un fitxer ja és al destí i el hash coincideix, no es torna a copiar.
- **No sobreescriu mai.** Si hi ha un fitxer diferent amb el mateix nom, el nou es desa amb el sufix `_CONFLICTE_1`.
- **Carpetes automàtiques.** Per defecte, `Projecte/01_BRUTS/Data_Dia/Càmera/Targeta`. L'estructura es pot canviar a *Preferències*.
- **Comprova què falta** abans de copiar, sense tocar res.
- **Informe a cada destí**, a la carpeta `_INFORMES`:
  - `.html`: informe llegible i imprimible.
  - `.csv`: llista de fitxers amb els seus hashos.
  - `.mhl`: llista de hashos en el format estàndard que fan servir les postproductores.
- Ignora els fitxers brossa del sistema (`.DS_Store`, `._*`, `.Spotlight-V100`, etc.).
- Recorda els destins i les dades de l'últim bolcat.

## Aspecte

- **Mac:** finestra translúcida (vibrancy), tipografia del sistema (SF Pro) i mode clar o fosc segons la configuració del sistema.
- **Windows:** el mateix disseny, però amb fons opac i tipografia Segoe UI, perquè la llicència de SF Pro només permet fer-la servir en sistemes Apple.

### Detalls
- **Partícules:** cada targeta i cada disc té una figura de partícules pròpia, que surt del seu nom, de manera que el mateix disc es veu sempre igual. Els colors surten d'una paleta discreta (salvia, crema, terra, sorra i corall), independent del color d'accent. Les partícules s'aparten quan hi passes el cursor per sobre i giren més de pressa com més ràpida és la transferència.
- **Velocitat:** mentre copia, es mostra en directe la velocitat de transferència de la targeta als discos (per exemple, 412 MB/s). En acabar, se'n mostra la mitjana.
- **Color d'accent:** es tria a *Preferències*. Pot ser el del sistema, un dels colors de macOS, el vermell de Desfilming o un color personalitzat. Cada ordinador recorda el seu.

## Barra de menús (Mac)

Per defecte, l'app viu a la **barra de menús**: una icona a dalt a la dreta i un panell que s'obre just a sota en clicar-la.

- **En connectar una targeta**, el panell s'obre sol.
- **Mentre copia o sincronitza**, la icona mostra el percentatge, i en acabar surt una notificació.
- **Per tancar el panell**, clica fora o prem Esc; la feina continua.
- **Per sortir de l'app**, fes clic dret a la icona i tria **Surt**, o clica **Surt** al peu del panell.
- **Mode finestra:** si la preferiu en una finestra normal, es canvia a *Preferències → On viu l'app*.

**Windows:** l'app viu a la **safata del sistema**, a baix a la dreta, al costat del rellotge. En clicar la icona, s'obre el panell just a sobre.
- **Mentre copia o sincronitza**, la icona mostra un anell de progrés i, si hi passes el ratolí per sobre, el percentatge. En acabar surt un avís de Windows.
- **Per sortir de l'app**, fes clic dret a la icona i tria **Surt**.
- Si Windows amaga la icona dins la fletxa «^», es pot deixar fixa: arrossega-la cap a la barra de tasques, o activa-la a *Configuració → Personalització → Barra de tasques → Altres icones de la safata*.
- També es pot canviar a mode finestra a *Preferències*.

## Sincronitza (comparar dues carpetes)

Pestanya **Sincronitza**: per exemple, el disc del projecte DMD → la carpeta de DMD al NAS.

1. Crea una sincronització amb l'origen (on hi ha el material bo) i el destí. Queda desada per a la propera vegada.
2. **Compara**. No es toca res: llegeix les dues carpetes i les classifica en:
   - **Falten al destí:** és a l'origen i no al destí. Per defecte, es copia.
   - **Versions diferents:** el mateix arxiu, amb contingut diferent als dos costats. Per defecte, guanya la versió més recent; obre-la per triar entre *la bona és la de l'origen*, *la del destí* o *no toquis res*.
   - **Només al destí:** per defecte, es deixa com està. Si el marques, es copia a l'origen.
   - Si un arxiu fa la mateixa mida a tots dos costats però té data diferent, en compara el contingut abans de decidir si és igual o diferent.
3. A l'arbre pots desmarcar carpetes o arxius que no vulguis copiar. Les exclusions de carpetes es desen per a la propera vegada.
4. **Sincronitza**. Cada arxiu es copia i es verifica. **No s'esborra mai res**: quan una versió en substitueix una altra, l'anterior es guarda a `_VERSIONS_ANTERIORS/<data>/` del mateix costat.
5. Quan acaba, torna a comparar les dues carpetes i et diu si han quedat **exactament iguals** (o iguals excepte el que has deixat fora). L'informe es desa a `_INFORMES` del destí.

## Com s'utilitza

1. **Connecta la targeta.** L'app la detecta sola (busca les carpetes `DCIM`, `PRIVATE`, `M4ROOT`, `XDROOT`, etc.) i en mostra la càmera, el nombre de clips, la mida i la data. També hi pots arrossegar una carpeta o triar-la a mà.
2. **Tria els discos de destí.** Els discos i NAS connectats apareixen a «També connectats»: un clic a **Fes-lo destí…** i ja està. Al Mac, el NAS ha d'estar muntat al Finder (`smb://…`); a Windows, ha de ser una unitat de xarxa.
3. Per a cada destí, l'app indica si la targeta ja hi és sencera (**Tot copiat**) o quants fitxers hi falten.
4. **Copia…** obre el full del bolcat:
   - Client, projecte, data (presa de la targeta), dia, càmera (detectada) i targeta.
   - L'arbre de carpetes que es crearà, amb les que **ja hi són** i les **noves**.
5. **Copia i verifica.** Quan surti «Còpia verificada… Ja pots formatar la targeta», es pot formatar.

## Com es genera l'instal·lador

### Opció A: GitHub (recomanada, no cal tenir res instal·lat)
1. Puja aquesta carpeta a un repositori privat de GitHub.
2. Ves a **Actions → Compila Desfilming Backup → Run workflow**.
3. Quan acabi, descarrega els artefactes:
   - `Desfilming-Backup-Mac.dmg`
   - `Desfilming-Backup-Windows-Setup.exe`

### Opció B: a mà
- **Mac:** cal tenir Python 3.10 o posterior. Executa `bash build_mac.sh` i es generarà `Desfilming-Backup-Mac.dmg`.
- **Windows:** cal tenir Python 3.10 o posterior i, opcionalment, Inno Setup 6. Executa `build_windows.bat` i es generarà `Desfilming-Backup-Windows-Setup.exe`.

Cada sistema s'ha de compilar en el seu propi sistema: el .dmg en un Mac i el .exe en un Windows.

## Instal·lació als ordinadors

- **Mac:** obre el .dmg i arrossega l'app a *Aplicacions*. Com que no està signada amb un compte d'Apple Developer, el primer cop cal fer **clic dret → Obre → Obre**. Si no deixa obrir-la, ves a *Configuració del Sistema → Privacitat i seguretat → Obre igualment*.
- **Windows:** executa l'instal·lador. Si surt l'avís de SmartScreen, fes clic a **Més informació → Executa igualment**.

Es pot instal·lar en tants equips com vulgueu. No necessita internet ni cap llicència.

## Estructura

```
app/core.py      motor de còpia i verificació; detecció de targetes, càmera i data
app/api.py       pont entre la interfície i el motor; preferències
app/ui/          interfície (HTML/CSS natiu, mode clar i fosc)
app/main.py      finestra de l'app (pywebview: WebKit al Mac, WebView2 a Windows)
tests/           proves del motor: python3 tests/test_core.py
packaging/       instal·lador de Windows (Inno Setup)
```
