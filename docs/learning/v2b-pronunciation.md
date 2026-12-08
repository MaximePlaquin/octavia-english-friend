# 🎓 V2b : la prononciation, concepts clés

## 1. Graphèmes, phonèmes et IPA
- **Un graphème** est une lettre écrite, **un phonème** est un son. *Think* a 5 lettres mais 4 sons : /θ ɪ ŋ k/.
- **L'IPA** (alphabet phonétique international) note chaque son par un symbole : θ (*th* de *think*), ð (*th* de *this*), ɪ (*ship*), iː (*sheep*), ʊ (*full*), uː (*fool*), ɹ (*r* américain), ʁ (*r* français).
- **Le G2P** (*grapheme-to-phoneme*) transforme du texte en sons attendus. On utilise **espeak-ng**, déjà installé avec Kokoro.

## 2. Pourquoi Whisper ne suffit pas
Whisper prédit des **mots**, et il est entraîné à comprendre malgré l'accent : il « corrige » ce qu'il entend. Pour juger la prononciation, il faut un modèle qui prédit des **sons** : wav2vec2, affiné sur des phonèmes IPA, renvoie « aɪ s ɪ ŋ k » si tu dis *I sink*.

## 3. wav2vec2 et le CTC
- **wav2vec2 :** le modèle a d'abord appris seul la structure de la parole sur des milliers d'heures d'audio sans transcription (apprentissage auto-supervisé). Il a ensuite été affiné pour reconnaître des phonèmes.
- **Ce qu'il produit :** une probabilité par phonème toutes les ~20 ms, plus un symbole « vide » (*blank*).
- **Le décodage CTC glouton :** on garde le meilleur symbole à chaque instant, on fusionne les répétitions, puis on retire les vides. `θθθ__ɪɪ_ŋk` devient `θ ɪ ŋ k`. Un vide entre deux symboles identiques permet de garder un vrai doublon.
- **Dans le code :** `audio/ctc.py`, en 30 lignes de numpy.

## 4. ONNX et la quantification int8
- **ONNX :** un format standard de réseau de neurones. Avec `onnxruntime` (déjà là pour Kokoro), on fait tourner le modèle sans PyTorch, qui pèse 2 Go.
- **int8 :** les poids sont stockés sur 8 bits au lieu de 32. Le modèle est 4 fois plus petit (318 Mo au lieu de 1,26 Go) et plus rapide, pour une perte minime. Résultat : 70 ms pour une phrase de 2 s.

## 5. L'alignement par programmation dynamique
On compare deux suites de sons de longueurs différentes. **Needleman-Wunsch** remplit un tableau `d[i][j]` = coût minimal pour aligner les `i` premiers sons attendus avec les `j` premiers sons entendus :
```
d[i][j] = min( d[i-1][j-1] + coût(substitution),
               d[i-1][j]   + 1   (son omis),
               d[i][j-1]   + 1 ) (son ajouté)
```
- **Le chemin optimal :** on le retrouve en remontant le tableau depuis la fin.
- **Semi-global :** un « euh » avant ou après la phrase ne coûte rien.
- **Les confusions connues sont bon marché** (0,4) : θ→s est alors vu comme **une** substitution, et pas comme un son omis plus un son ajouté.
- C'est le même algorithme que la distance de Levenshtein, ou que l'alignement de séquences d'ADN.

## 6. Le bruit des faux positifs
Un coach qui te corrige à tort perd ta confiance. On empile donc des filtres :
- seulement les confusions connues des francophones ;
- seulement sur les voyelles accentuées ;
- pas quand le modèle hésite (confiance < 0,5) ;
- pas sur un mot sauté ;
- au plus 2 points par essai.

**La leçon apprise :** filtrer avec les mots de Whisper semblait une bonne idée, mais quand tu dis « sink », Whisper écrit « sink », ce qui masquait justement l'erreur. Tester de bout en bout sur des cas réels révèle ce genre de piège.

## 7. Le retour sans LLM
Les explications viennent d'un tableau écrit à la main (`confusions.toml`) : elles sont justes par construction, instantanées et gratuites. Un LLM inventerait parfois des explications phonétiques fausses. **Le principe :** quand la réponse est connue d'avance, pas besoin de modèle.

## 8. Tester avec de faux accents
Kokoro peut lire de l'IPA brute. On lui fait dire « aɪ sˈɪŋk » (un faux accent français) et on vérifie que l'erreur est trouvée. C'est un test de bout en bout, sans humain et sans coût (`octavia-voice check`). **Sa limite :** Kokoro reste une voix de synthèse, donc le vrai calibrage se fait sur ta voix.

## Pour aller plus loin
- **Lire dans cet ordre :** `pronunciation/align.py`, `pronunciation/assess.py`, `core/drill.py`.
- **Exercice :** enregistre-toi sur 5 phrases, rejoue-les avec `/attempt` dans le terminal, et regarde quand l'outil se trompe.
