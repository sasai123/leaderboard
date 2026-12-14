# 🏴 CTF Team Leaderboard

Classement de la team sur **Hack The Box**, **TryHackMe** et **Root-Me**, mis à jour automatiquement toutes les 3 h, avec annonces sur Discord.

**Coût : 0 €.** Pas de serveur à gérer :

```
GitHub Actions (toutes les 3h)          GitHub Pages (site statique)
┌──────────────────────────────┐        ┌─────────────────────────┐
│ scripts/fetch_stats.py       │        │ docs/index.html         │
│  → API HTB / THM / Root-Me   │──push──▶  lit data.json          │
│  → écrit docs/data.json      │        │  et history.json        │
│  → webhook Discord           │        └─────────────────────────┘
└──────────────────────────────┘
```

Les clés API restent dans les *secrets* GitHub : elles ne sont jamais envoyées au navigateur.

---

## 1. Installation (10 minutes)

### a) Créer le dépôt
1. Crée un compte sur [github.com](https://github.com) si besoin.
2. **New repository** → nom par ex. `leaderboard` → **Public** (obligatoire pour GitHub Pages gratuit).
3. Envoie les fichiers de ce dossier :
   ```bash
   git init && git add . && git commit -m "init"
   git branch -M main
   git remote add origin https://github.com/<toi>/leaderboard.git
   git push -u origin main
   ```

### b) Récupérer les clés API

| Plateforme | Où la trouver | Nom du secret |
|---|---|---|
| Hack The Box | app.hackthebox.com → *Profile Settings* → *App Tokens* → Create (durée max) | `HTB_TOKEN` |
| Root-Me | [root-me.org/?page=preferences](https://www.root-me.org/?page=preferences) → onglet clé API | `ROOTME_API_KEY` |
| TryHackMe | rien à faire, les profils publics suffisent | — |
| Discord (optionnel) | Paramètres du salon → Intégrations → Webhooks → Nouveau → *Copier l'URL* | `DISCORD_WEBHOOK` |

Dans le dépôt GitHub : **Settings → Secrets and variables → Actions → New repository secret**, et ajoute chacun.

> Une seule clé par plateforme suffit (la tienne) : elle sert à lire les profils publics de tous les membres.

### c) Activer GitHub Pages
**Settings → Pages** → *Source* : `Deploy from a branch` → Branch `main`, dossier `/docs` → Save.

Ton site sera sur `https://<toi>.github.io/leaderboard/`.

### d) Premier lancement
**Actions** → *Update leaderboard* → **Run workflow**. Après ~1 minute le site affiche les vrais chiffres.

---

## 2. Ajouter / retirer des membres

Édite `members.json` (directement sur GitHub, icône ✏️) :

```json
{
  "pseudo": "Neo",
  "htb_id": 123456,
  "thm_username": "neo",
  "rootme_id": 123456
}
```

- **htb_id** : le nombre à la fin de l'URL du profil `app.hackthebox.com/profile/123456`
- **thm_username** : le pseudo dans `tryhackme.com/p/<pseudo>`
- **rootme_id** : l'ID numérique Root-Me (visible dans `api.www.root-me.org/auteurs?nom=<pseudo>` une fois connecté, ou dans l'URL de certains liens du profil)
- Mets `null` si le membre n'a pas de compte sur une plateforme.

Le profil HTB du membre doit être **public** (HTB → Settings → Make my profile public).

---

## 3. Personnaliser

- **Nom de la team** : `TEAM_NAME` en haut du `<script>` dans `docs/index.html`.
- **Fréquence** : la ligne `cron` dans `.github/workflows/update.yml` (`"17 */1 * * *"` = toutes les heures). Évite moins d'1 h : Root-Me limite fortement les requêtes.
- **Score général** : sur chaque plateforme, le meilleur de la team vaut 1000 et les autres sont au prorata ; le score général est la somme. Ça évite que les milliers de points THM écrasent les points HTB. Formule dans `compute()` de `scripts/fetch_stats.py`.

---

## 4. Tester en local

```bash
python3 scripts/fetch_stats.py --demo        # fausses données
cd docs && python3 -m http.server 8000      # puis ouvre http://localhost:8000
```

Avec tes vraies clés :
```bash
export HTB_TOKEN=... ROOTME_API_KEY=...
python3 scripts/fetch_stats.py --debug --no-discord
```
`--debug` affiche les réponses brutes des API : pratique si une plateforme renomme un champ.

---

## 5. Dépannage

| Symptôme | Cause probable |
|---|---|
| ⚠ jaune à côté d'un score | L'API a échoué ; la dernière valeur connue est affichée. Regarde les logs de l'action. |
| HTB `401` | Token expiré → régénère-le et mets à jour le secret. |
| Root-Me `429` / `401` | Trop de requêtes (augmente la pause dans `FETCHERS`) ou clé invalide. |
| THM `403` | TryHackMe bloque parfois les IP de GitHub (Cloudflare). Relance plus tard ; si ça persiste, voir alternative ci-dessous. |
| Le cron ne tourne plus | GitHub désactive les workflows planifiés après 60 jours sans activité sur le dépôt : réactive-le dans l'onglet Actions. |

**Alternative d'hébergement** si un jour tu veux un vrai backend (bot Discord interactif, `/rank` etc.) : Cloudflare Workers + KV, Deno Deploy ou Koyeb ont des offres gratuites. Pour un simple leaderboard, GitHub Actions + Pages reste le plus simple.
