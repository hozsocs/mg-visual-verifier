# Mestergenerál – nyilvános galéria vizuális teszt

Ez a teszt kizárólag a publikus mestergeneral.hu oldalt ellenőrzi. Nem kapcsolódik a WP adminhoz, nem tartalmaz jelszót, nem cserél és nem töröl fájlt. A GitHub Actions szabványos ubuntu-latest futtatója nyilvános repositoryban díjmentes. Ne használj nagyobb fizetős futtatót.

## Üzembe helyezés és futás
1. Hozz létre egy külön **public** repositoryt, például `mg-visual-verifier` néven. Sem titok, sem nem nyilvános tartalom nem kerülhet ide.
2. A ZIP tartalmát a repository gyökerébe kell másolni úgy, hogy a rejtett .github/workflows/visual.yml is bekerüljön. A workflow csak olvasási jogosultságot kap.
3. Ellenőrizd az Actions futást: a kód első, tényleges Chromium-tesztjét ezen a futtatón kell elvégezni. A job.json módosítása push futást indít, kézzel is indítható.
4. A job.json az aktuális, nyilvános BNA galéria 13/54. diája (6911) ELŐTTE vizsgálatára van kitöltve. Csak sikeres `passed: true`, mindkét nézet tényleges ellenőrzése és az evidence átnézése után engedhető a támogatott WPVibe register/apply művelet. A csere után `phase` értéke `after`, majd új push és új teszt.
5. A két futás captionjeinek és a screenshotoknak egyezniük kell, a fájlokat a WPVibe SHA/HTTP nyugtáival egyeztesd. A kiadás és archiválás továbbra is WPVibe-on történik, az automatikus törlés nincs engedélyezve.
6. A kimenet a GitHub Actions futás public-gallery-evidence ZIP-jében van: receipt.json, két méretben galéria, lightbox és viewport screenshot. Hiba esetén, ha készülhetett, failure screenshot. A nyilvános artifact csak 1 napig marad meg.
7. Ha a robot a GitHub-integrációtól nem kap workflow-írási jogosultságot, a workflow fájlt kézzel kell a repo-ba feltölteni. A későbbi job.json frissítéshez csak a normál tartalomírás kell. Sem WP-jelszó, sem privát Drive-adat nem szükséges.

## Biztonsági kapuk
- Exact host és URL-ek; privát/admin URL, query, jelszó, idegen origin inputként tiltott.
- Az eredeti és a WebP kép letöltésének HTTP státusza, MIME, SHA256 és valódi képméret.
- Az eredeti és WebP képtartalom RGB MAE <= 2,5 és RMSE <= 7,5 (0–255), az alfa változatlan. Ezek konzervatív mérnöki küszöbök, nem formális minőségbizonyítványok; a képernyőképek vizuális összevetése is szükséges.
- Valódi galéria és lightbox, asztali 1366 és mobil szélesség 320 px. A mobil viewport nem valódi fizikai telefon, hanem reszponzív Chromium.
- Bármilyen hiba esetén fail-closed. A program nem ír WordPressbe, nem old fel hibás nyugtát, és nem törölhet.
- 10 sikeres helyi Python-egységteszt; a valós webes Chromium-futtatás még nincs ellenőrizve. A helyi ellenőrző környezetben a böngészőbináris hiányzott.

