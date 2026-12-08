# 🎓 V2 : la voix, concepts clés

## 1. Le pipeline audio
```
note Telegram (OGG/Opus) ─décoder─▶ PCM 16 kHz mono ─Whisper─▶ texte
texte ─Octavia (le même chemin que le texte)─▶ réponse
réponse sans 💡 ─Kokoro─▶ PCM 24 kHz ─encoder─▶ OGG/Opus 48 kHz ─▶ note vocale
```
- **Le PCM :** le son « brut », c'est-à-dire une suite de nombres (des échantillons), ici des `float32` entre -1 et 1.
- **Le taux d'échantillonnage :** le nombre d'échantillons par seconde. Whisper veut 16 000, Kokoro produit 24 000 et Opus travaille à 48 000. On **rééchantillonne** entre les étapes.
- **Opus :** un codec, qui compresse le son. OGG est le **conteneur**, l'enveloppe qui transporte le son compressé. Une note de 12 s pèse environ 48 Ko.
- **Dans le code :** `audio/codec.py`, avec PyAV (des bindings Python des bibliothèques de ffmpeg).

## 2. Un calcul lourd dans un programme asyncio
Whisper occupe le CPU pendant environ 2 s. S'il tournait directement dans la boucle d'événements, **tout** le bot serait gelé pendant ce temps (y compris l'indicateur « en train d'enregistrer… »).
- **La solution :** `await asyncio.to_thread(fonction)`. La fonction tourne dans un thread à part, et la boucle continue de vivre pendant ce temps.
- **Pourquoi un thread suffit ici :** CTranslate2 et ONNX Runtime relâchent le GIL pendant leurs calculs en C++. Le thread Python attend donc sans bloquer les autres.

## 3. Le chargement paresseux et le verrou
Un modèle de 480 Mo ne se charge pas à chaque message. On le charge **une fois**, au premier besoin, et on le garde en mémoire.
```python
async with self._lock:  # deux appels simultanés n'ont pas à charger deux fois
    if self._model is None:
        self._model = await asyncio.to_thread(self._load)
```
- **Le préchauffage :** au démarrage, une tâche de fond charge les modèles. Ta première note n'attend donc pas.
- **Les imports paresseux :** `faster_whisper` n'est importé qu'à l'usage. La CLI et les tests restent rapides.

## 4. Les ports, une deuxième fois
Comme pour les LLM (ADR-009), `core/voice.py` ne connaît que les protocoles `SpeechToText` et `TextToSpeech`.
- **En production :** Whisper et Kokoro.
- **Dans les tests :** `FakeSTT` et `FakeTTS`, sans modèle, avec des tests instantanés.
- **Changer de moteur** (un STT dans le cloud, par exemple) ne toucherait pas à `core/`.

## 5. Dégrader étage par étage
Chaque étage peut échouer sans emporter les autres :

| Panne | Ce que tu reçois |
|---|---|
| Modèles absents | « Text me instead » |
| Silence | « I couldn't catch anything » (0 appel LLM) |
| TTS en échec | La réponse en texte seul |
| LLM en échec | Le message d'excuse habituel, sans voix |

## 6. Un biais vers l'anglais pour la langue
Whisper donne une probabilité par langue. Avec un accent français, il peut hésiter (en 0,45 / fr 0,55). Transcrire en français de l'anglais avec accent produirait du charabia. On exige donc `p(fr) ≥ 0,6` **et** `p(fr) > p(en)` (`choose_language` dans `audio/text.py`).
- **Le principe :** quand une erreur est plus coûteuse que l'autre, on biaise la décision dans le sens le moins coûteux.

## 7. La vie privée
L'audio est téléchargé **en mémoire** (`download_as_bytearray`), transcrit, puis oublié. Rien n'est écrit sur le disque, rien ne sort de ta machine sauf le texte envoyé au LLM. Comme pour le texte, la transcription n'apparaît dans les logs qu'au niveau DEBUG.

## Pour aller plus loin
- **Lire dans cet ordre :** `core/voice.py`, `audio/stt.py`, `audio/codec.py`, puis `handlers.voice_message`.
- **Exercice :** ajoute une commande `/voice slow` qui règle `TTS_SPEED=0.85`, pour mieux comprendre Octavia au début.
