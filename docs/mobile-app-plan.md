# Plan — app mobile pour la X6h (Expo)

Objectif : faire depuis l'iPhone, sans le Mac, tout ce que fait l'outil Python :
- fiches tâche ;
- tickets en markup ;
- réglages calibrés ;
- impression rapide (≈ 3,4 s par ticket).

**Choix : Expo (React Native, TypeScript)**, décidé le 24/10/2026 à la place d'une app native SwiftUI. La v1 vise l'iPhone et les fiches tâche. Le même code pourra servir sur Android.

## Ce que l'app reprend (vérifié sur la X6h)

| Sujet | Acquis |
|---|---|
| Liaison | **BLE uniquement**. Service `AE30`. Données écrites sur `AE01` sans réponse, par blocs de 180 octets (MTU 185, donc 182 utiles). Notifications `AE02` : pause et reprise (`0xAE`), réponse d'état `0xA3` = fin d'impression. |
| Profil X6h | 384 px de large, 200 dpi, compression RLE, ordre des bits LSB d'abord, ancien format (sans préfixe `0x12`). |
| Job | Densité `A4`, énergie `AF`, mode `BE`, vitesse `BD`, lignes `A2` (brutes) ou `BF` (RLE), puis `BD`, `A1` ×2 (12 mm d'avance), `BD` et `A3`. CRC8 polynôme `0x07`. |
| Réglages | Énergie 3000 et densité 5 : 3,4 s au lieu de 8 s. C'est l'énergie qui compte, la valeur de vitesse change peu. Vers 2000, plus rien n'est visible. |
| Mise en page | Markup `#` `^` `>` `\|` `**` `---` `===` `___` `[box N]` `[space N]` `\`, police Helvetica Bold (fournie avec iOS), lignes serrées sur la hauteur d'encre. |
| Fiche tâche | Date de création, titre, description littérale, échéance (ligne à remplir ou texte), cadre de notes de 35 mm, 10 mm de marge en bas. |

Le code Python ([protocol](../timiniprint/protocol), [receipt.py](../timiniprint/rendering/converters/receipt.py), [task.py](../timiniprint/app/task.py), [bleak_adapter.py](../timiniprint/transport/bluetooth/adapters/bleak_adapter.py)) sert de **spécification de référence**.

## Architecture

```
mobile/                 app Expo (SDK 58), dans ce dépôt
  src/protocol/         portage de timiniprint/protocol : paquets et CRC8, commandes,
                        encodeur de lignes RLE/brut, job, découpage en écritures,
                        lecture des messages 0xAE et 0xA3, profil X6h
  src/render/           portage du markup, de la mise en page des tickets et de la
                        fiche tâche ; rendu Skia en 1 bit
  src/printer/          liaison BLE, envoi avec contrôle de flux et attente de fin,
                        état de l'imprimante partagé par les écrans
  src/state/            réglages et historique
  src/app/              écrans (Expo Router)
```

### Bibliothèques

| Besoin | Choix | Remarque |
|---|---|---|
| BLE | `react-native-ble-plx` 3.5 | Pas de module Bluetooth officiel chez Expo. Plugin de configuration pour la permission iOS. |
| Rendu 1 bit | `@shopify/react-native-skia` 2.14 | Surface CPU de 384 px, Helvetica Bold du système, glyphes sans anticrénelage, lecture des pixels. |
| Navigation | Expo Router | Onglets dans `src/app/(tabs)/`, lien `timini://print-task`. |
| Réglages, historique | `expo-sqlite/kv-store` | Valeurs JSON synchrones. |

### Points techniques

- **Build de développement.** Expo Go de l'App Store s'arrête au SDK 54. L'app (SDK 58) se lance donc sur l'iPhone avec `npx expo run:ios --device` (`expo-dev-client`, Xcode sur le Mac). Avec un compte Apple gratuit, l'app est à réinstaller tous les 7 jours. EAS Build et `eas go` (Expo Go via TestFlight) demandent un compte développeur payant.
- **Connexion instantanée.** Après le premier appairage, l'app garde l'identifiant de l'imprimante et s'y connecte sans scan. Cet identifiant est propre à chaque téléphone : celui du Mac (`05E932A8…`) ne vaut pas pour l'iPhone.
- **Contrôle de flux.** Écritures sans réponse sur `AE01` par blocs de 180 octets (`iterTransferChunks`). Les notifications `AE02` passent par `PrinterMessageParser` : pause et reprise `0xAE`, puis réponse `0xA3` en fin d'impression. Une fiche représente environ 60 écritures : le débit à travers le pont JavaScript ↔ natif est à mesurer en phase 2.
- **Rendu.** Skia dessine la fiche sur 384 px de large en Helvetica Bold, dimensionnée comme en Python (35 chiffres par ligne). Les pixels sont ensuite seuillés à 1 bit. Android n'a pas Helvetica : il faudrait une police libre proche.
- **Siri et Raccourcis.** Le plus simple : un raccourci (« Dis Siri, nouvelle tâche ») ouvre un lien `timini://…`, puis l'app s'ouvre et imprime. Le schéma `timini` est déjà déclaré. Pour imprimer sans ouvrir l'app, il faut un App Intent natif en Swift, dans un module Expo. À décider en phase 5.

### Écrans

1. **Nouvelle tâche** :
   - champs : titre, description multiligne, échéance (ligne à remplir, date ou texte libre), hauteur des notes ;
   - aperçu en direct du ticket ;
   - bouton « Imprimer » avec l'état : connexion, envoi, impression, puis « fait en 3,4 s ».
2. **Ticket libre** : éditeur visuel (WYSIWYG) par blocs. Les blocs sont :
   - texte et titre ;
   - ligne de prix ;
   - trait ;
   - ligne à remplir ;
   - cadre ;
   - espace.

   Le bloc touché se tape sur place, dans la police et la taille imprimées ; les autres sont dessinés comme à l'impression. Les blocs passent directement au moteur de mise en page, sans markup.
3. **Imprimante** :
   - appairage ;
   - état : connectée, papier, erreurs remontées par `0xA3` ;
   - réglages : énergie, densité, vitesse, colonnes, interligne ;
   - ticket de test, avance et recul du papier par pas réglable (24 mm par défaut).
4. **Historique** : tâches imprimées, réimpression en un geste.

## Phases

| Phase | Contenu | Livrable / critère | Estimation |
|---|---|---|---|
| 0. Socle ✅ | Projet Expo SDK 58 (TypeScript) dans `mobile/`, Jest, ESLint, CI. `tools/export_fixtures.py` exporte les cas de test du Python. | Tests, types et lint passent en CI | fait |
| 1. Protocole ✅ | Encodeur TypeScript et lecteur de messages | Octets **identiques** aux fixtures Python | fait |
| 2. BLE ✅ | Build de développement, module BLE, session : recherche de la X6h, envoi, pause/reprise, fin d'impression, reconnexion. Temps et état renvoyé dans l'onglet Imprimante. | Ticket exemple imprimé depuis l'iPhone en ≤ 4 s (énergie 3000) | impression validée sur l'iPhone le 24/10/2026 |
| 3. Rendu ✅ | Markup complet et fiche tâche avec Skia | Mêmes règles de mise en page que `--preview` (testées). Pas au pixel près : Skia et FreeType ne pixelisent pas pareil. | fait |
| 4. App ✅ | Expo Router, écrans, aperçu, éditeur visuel de tickets, réglages, historique | Fiche tâche imprimée depuis le formulaire | fait |
| 5. Intégrations (lien ✅) | Raccourci et Siri par lien `timini://print-task`. Restent : App Intent natif si l'impression app fermée est voulue, extension de partage. | « Dis Siri, nouvelle tâche » imprime | lien fait, le reste à décider |
| 6. Finition (en partie ✅) | Messages d'erreur (Bluetooth, imprimante introuvable, pause trop longue, état ≠ 0), icône. Reste l'installation durable. | App installée durablement sur ton iPhone | selon le compte Apple |

**Reste, au choix :** l'App Intent natif (1 à 2 jours) et l'extension de partage (1 à 2 jours).

## Tests

- **`npm test` (Jest).** Les fixtures générées par le Python garantissent une parité exacte du protocole (octet pour octet), du découpage du markup et des fiches tâche. `tests/test_mobile_fixtures.py` échoue si elles ne sont plus à jour.
- **Rendu.** Les règles de mise en page (taille de police, centrage, colonnes, retours à la ligne, cadres, espaces en millimètres) sont testées avec une police factice ; le rendu Skia se vérifie à l'œil dans le simulateur.
- **Envoi.** Une fausse imprimante teste le découpage, la pause et la reprise, le délai dépassé et l'attente de la réponse `0xA3`.
- **Simulateur.** Il n'a pas de Bluetooth : tout marche sauf l'impression, qui affiche un message clair.
- **Sur l'iPhone, avec la X6h.** Liste à dérouler :
  - appairage ;
  - impression ;
  - pause et reprise ;
  - fin de papier ;
  - imprimante éteinte puis rallumée ;
  - impression par Siri.

## Risques et points à valider

1. **Une seule connexion à la fois.** Si le démon du Mac est connecté en BLE, l'iPhone ne pourra pas se connecter. Il faudra l'arrêter, ou compter sur sa déconnexion après inactivité.
2. **Débit du pont JavaScript.** À mesurer en phase 2. S'il ralentit l'envoi, on écrira le job entier en un seul appel natif.
3. **Impression app fermée.** Il faut du Swift (App Intent). Sinon, l'app s'ouvre le temps d'imprimer.
4. **Les octets de la réponse `0xA3` (`00 0e 28`) restent à décoder.** Le premier octet à `01` accompagnait un ticket coupé. Batterie et température sont probables mais non confirmées. L'app affichera d'abord les valeurs brutes.
5. **Installation.** Un compte Apple gratuit impose de réinstaller l'app tous les 7 jours. L'Apple Developer Program (99 $/an) donne des profils d'un an, TestFlight et EAS Build.
6. **ESLint 9.** La config Expo du SDK 58 ne supporte pas encore ESLint 10.

## Décisions restantes

1. **Compte développeur** payant ou non (avant la phase 6).
2. **Siri** : app qui s'ouvre (lien `timini://`, sans code natif) ou impression app fermée (App Intent en Swift).

## Prochaine étape proposée

Essayer l'app sur l'iPhone avec la X6h (démon du Mac arrêté) :
- ticket de test et fiche tâche ;
- temps affiché dans l'onglet Imprimante ;
- lien `timini://print-task?title=Essai` ouvert depuis Safari ou Raccourcis.
